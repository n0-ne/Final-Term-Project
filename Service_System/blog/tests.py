from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .models import CheckoutConfirmation, Inventory, Loan, LoanItem, Post, ReturnConfirmation, ReturnInspection


class ReturnInspectionAPITest(APITestCase):
    def setUp(self):
        self.media_root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(override_settings(MEDIA_ROOT=self.media_root))
        self.user = get_user_model().objects.create_user(username='reviewer5716')
        self.token = Token.objects.create(user=self.user)
        self.loan = Loan.objects.create(number=5716)

    def test_upload_and_retrieve_a_pending_inspection(self):
        image = BytesIO()
        Image.new('RGB', (8, 8), 'white').save(image, format='PNG')
        photo = SimpleUploadedFile('return-5716.png', image.getvalue(), content_type='image/png')
        endpoint = reverse('return-inspection-list')

        anonymous = self.client.post(endpoint, {'loan': self.loan.number}, format='multipart')
        self.assertEqual(anonymous.status_code, status.HTTP_401_UNAUTHORIZED)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')
        created = self.client.post(endpoint, {'loan': self.loan.number, 'photo': photo}, format='multipart')
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)

        pk = created.data['id']
        detail_url = reverse('return-inspection-detail', kwargs={'pk': pk})
        self.assertTrue(created['Location'].endswith(detail_url))
        retrieved = self.client.get(detail_url)
        self.assertEqual(retrieved.status_code, status.HTTP_200_OK)
        self.assertEqual(retrieved.data['id'], pk)
        self.assertEqual(retrieved.data['loan'], 5716)
        self.assertEqual(retrieved.data['status'], 'pending')
        self.assertEqual(retrieved.data['status_display'], '검수 대기')
        self.assertEqual(retrieved.data['photo'], created.data['photo'])

        inspection = ReturnInspection.objects.get(pk=pk)
        self.assertEqual(inspection.submitted_by, self.user)
        with inspection.photo.open('rb') as stored_photo:
            self.assertEqual(stored_photo.read(), image.getvalue())

        self.client.credentials()
        self.client.force_login(self.user)
        browse = self.client.get(endpoint, HTTP_ACCEPT='text/html')
        self.assertContains(browse, 'name="loan"')
        self.assertContains(browse, 'name="photo"')

        self.client.logout()
        other = get_user_model().objects.create_user(username='other-reviewer')
        self.client.force_authenticate(user=other)
        self.assertEqual(self.client.get(detail_url).status_code, status.HTTP_404_NOT_FOUND)

    def test_dark_photo_is_accepted_for_inspection(self):
        photo = Image.new('L', (10, 10), 0)
        image = BytesIO()
        photo.save(image, format='PNG')
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')
        response = self.client.post(reverse('return-inspection-list'), {
            'loan': self.loan.number,
            'photo': SimpleUploadedFile('dark.png', image.getvalue(), content_type='image/png'),
        }, format='multipart')

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        inspection = ReturnInspection.objects.get()
        self.assertEqual(inspection.status, ReturnInspection.Status.PENDING)
        with inspection.photo.open('rb') as stored:
            self.assertEqual(stored.read(), image.getvalue())

    def test_invalid_photo_does_not_create_an_inspection(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')
        response = self.client.post(reverse('return-inspection-list'), {
            'loan': self.loan.number,
            'photo': SimpleUploadedFile('bad.png', b'not an image', content_type='image/png'),
        }, format='multipart')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(ReturnInspection.objects.exists())

    def test_edge_claims_one_return_and_publishes_its_result(self):
        image = BytesIO()
        Image.new('RGB', (10, 10)).save(image, format='PNG')
        inspection = ReturnInspection.objects.create(
            loan=self.loan, submitted_by=self.user,
            photo=SimpleUploadedFile('original.png', image.getvalue(), content_type='image/png'),
        )
        claim_url = reverse('return-inspection-claim')
        self.assertEqual(self.client.post(claim_url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')
        self.assertEqual(self.client.post(claim_url).status_code, status.HTTP_403_FORBIDDEN)

        edge = get_user_model().objects.create_user(username='edge-test', is_staff=True)
        token = Token.objects.create(user=edge)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        claimed = self.client.post(claim_url)
        self.assertEqual(claimed.status_code, status.HTTP_200_OK)
        self.assertEqual(claimed.data['id'], inspection.pk)
        self.assertEqual(claimed.data['status'], 'processing')
        self.assertIsNone(claimed.data['previous_inspection'])
        self.assertEqual(self.client.post(claim_url).status_code, status.HTTP_204_NO_CONTENT)

        original_url = reverse('return-inspection-original', kwargs={'pk': inspection.pk})
        original = self.client.get(original_url)
        self.assertEqual(original.status_code, status.HTTP_200_OK)
        self.assertEqual(b''.join(original.streaming_content), image.getvalue())
        original.close()

        result_url = reverse('return-inspection-result', kwargs={'pk': inspection.pk})
        detection = '[{"label":"mouse","confidence":0.9,"bbox":[0.1,0.1,0.9,0.9]}]'
        vr_tag = {'asset_id': 'VR-01', 'bbox': [0.2, 0.3, 0.4, 0.6]}
        duplicate = self.client.post(result_url, {
            'result_image': SimpleUploadedFile('result.png', image.getvalue(), content_type='image/png'),
            'detections': detection,
            'vr_tags': json.dumps([vr_tag, vr_tag]),
        }, format='multipart')
        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('vr_tags', duplicate.data)
        inspection.refresh_from_db()
        self.assertEqual(inspection.status, ReturnInspection.Status.PROCESSING)
        result = self.client.post(result_url, {
            'result_image': SimpleUploadedFile('result.png', image.getvalue(), content_type='image/png'),
            'detections': detection,
            'vr_tags': json.dumps([vr_tag]),
        }, format='multipart')
        self.assertEqual(result.status_code, status.HTTP_200_OK)
        self.assertEqual(result.data['id'], inspection.pk)
        self.assertEqual(result.data['status'], 'analyzed')
        self.assertEqual(result.data['detection_counts'], {'laptop': 0, 'keyboard': 0, 'mouse': 1})
        self.assertEqual(result.data['vr_tags'], [vr_tag])
        self.assertTrue(result.data['result_image'])

        self.client.credentials()
        self.client.force_login(self.user)
        web = self.client.get(reverse('inspection_result_detail', kwargs={'pk': inspection.pk}))
        self.assertContains(web, f'검수 ID <strong>{inspection.pk}</strong>')
        self.assertContains(web, '마우스 1개')
        self.assertContains(web, 'VR 태그 확인 1개')
        self.assertContains(web, 'VR-01')

    def test_edge_can_claim_a_specific_pending_inspection(self):
        older = ReturnInspection.objects.create(loan=self.loan, submitted_by=self.user, photo='returns/older.png')
        selected = ReturnInspection.objects.create(loan=self.loan, submitted_by=self.user, photo='returns/selected.png')
        url = reverse('return-inspection-claim-inspection', args=[selected.pk])
        self.assertEqual(self.client.post(url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')
        self.assertEqual(self.client.post(url).status_code, status.HTTP_403_FORBIDDEN)

        edge = get_user_model().objects.create_user(username='edge-target-test', is_staff=True)
        token = Token.objects.create(user=edge)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['id'], selected.pk)
        selected.refresh_from_db()
        older.refresh_from_db()
        self.assertEqual(selected.status, ReturnInspection.Status.PROCESSING)
        self.assertEqual(selected.claimed_by, edge)
        self.assertEqual(older.status, ReturnInspection.Status.PENDING)
        self.assertEqual(self.client.post(url).status_code, status.HTTP_409_CONFLICT)
        missing = reverse('return-inspection-claim-inspection', args=[selected.pk + 1])
        self.assertEqual(self.client.post(missing).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.post(reverse('return-inspection-claim')).data['id'], older.pk)

    def test_claim_compares_with_latest_earlier_analysis_for_the_same_loan(self):
        completed = ReturnInspection.Status.ANALYZED
        photo = 'returns/example.png'
        ReturnInspection.objects.create(
            loan=self.loan, submitted_by=self.user, photo=photo, status=completed,
        )
        previous = ReturnInspection.objects.create(
            loan=self.loan, submitted_by=self.user, photo=photo, status=completed,
            detections=[{'label': 'mouse'}, {'label': 'mouse'}],
        )
        ReturnInspection.objects.create(
            loan=self.loan, submitted_by=self.user, photo=photo, status=ReturnInspection.Status.PROCESSING,
        )
        ReturnInspection.objects.create(
            loan=Loan.objects.create(number=5717), submitted_by=self.user, photo=photo, status=completed,
        )
        candidate = ReturnInspection.objects.create(loan=self.loan, submitted_by=self.user, photo=photo)
        ReturnInspection.objects.create(
            loan=self.loan, submitted_by=self.user, photo=photo, status=completed,
        )

        edge = get_user_model().objects.create_user(username='edge-count-test', is_staff=True)
        token = Token.objects.create(user=edge)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        claimed = self.client.post(reverse('return-inspection-claim'))
        self.assertEqual(claimed.status_code, status.HTTP_200_OK)
        self.assertEqual(claimed.data['id'], candidate.pk)
        self.assertEqual(claimed.data['previous_inspection'], {
            'id': previous.pk,
            'detection_counts': {'laptop': 0, 'keyboard': 0, 'mouse': 2},
        })


    def test_web_lists_pending_inspections_for_the_owner(self):
        inspection = ReturnInspection.objects.create(
            loan=self.loan, submitted_by=self.user, photo='returns/example.png',
        )
        home = self.client.get('/')
        self.assertRedirects(home, reverse('inspection_results'), fetch_redirect_response=False)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse('inspection_results')), '검수 대기')
        detail = reverse('inspection_result_detail', kwargs={'pk': inspection.pk})
        self.assertContains(self.client.get(detail), '반납 원본 사진')
        self.assertNotContains(self.client.get(detail), '관리자 검수 메모 편집')

        other = get_user_model().objects.create_user(username='other-web-reviewer')
        self.client.force_login(other)
        self.assertNotContains(self.client.get(reverse('inspection_results')), '검수 대기')
        self.assertEqual(self.client.get(detail).status_code, status.HTTP_404_NOT_FOUND)

    def test_legacy_blog_routes_are_closed(self):
        for url in ('/post/new/', '/js_test/', '/api_root/Post/'):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, status.HTTP_404_NOT_FOUND)

    def test_admin_can_edit_the_inspection_note(self):
        inspection = ReturnInspection.objects.create(
            loan=self.loan, submitted_by=self.user, photo='returns/example.png',
        )
        admin_user = get_user_model().objects.create_superuser(username='inspection-admin')
        admin_url = reverse('admin:blog_returninspection_change', kwargs={'object_id': inspection.pk})
        self.client.force_login(admin_user)
        response = self.client.post(admin_url, {'review_note': '사진과 실물 확인', '_save': '1'})
        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        inspection.refresh_from_db()
        self.assertEqual(inspection.review_note, '사진과 실물 확인')
        self.assertEqual(inspection.status, ReturnInspection.Status.PENDING)
        detail = reverse('inspection_result_detail', kwargs={'pk': inspection.pk})
        self.assertContains(self.client.get(detail), '사진과 실물 확인')
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(detail), '사진과 실물 확인')


class ReturnConfirmationTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.borrower = users.create_user(username='f2-borrower')
        cls.edge = users.create_user(username='f2-edge', is_staff=True)
        cls.reviewer = users.create_user(username='f2-reviewer', is_staff=True)
        cls.reviewer.user_permissions.add(Permission.objects.get(
            content_type__app_label='blog', codename='change_returninspection',
        ))
        cls.loan = Loan.objects.create(number=5716)
        cls.inspection = ReturnInspection.objects.create(
            loan=cls.loan, submitted_by=cls.borrower, photo='returns/f2-example.jpg',
            result_image='returns/results/f2-example.jpg', status=ReturnInspection.Status.ANALYZED,
            detections=[{'label': 'laptop'}, {'label': 'keyboard'}, {'label': 'mouse'}, {'label': 'mouse'}],
        )

    def test_shortage_can_be_confirmed_after_manual_check_only_once_per_loan(self):
        planned = LoanItem.objects.create(loan=self.loan, equipment='mouse', quantity=3)
        detail = reverse('inspection_result_detail', kwargs={'pk': self.inspection.pk})
        confirm = reverse('confirm_return', kwargs={'pk': self.inspection.pk})
        self.client.force_login(self.reviewer)
        response = self.client.get(detail)
        self.assertIn({'label': '마우스', 'planned': 3, 'actual': 2, 'manual': None, 'status': '누락 의심 1개'},
                      response.context['comparison'])
        self.assertContains(response, '사진과 실물을 확인했습니다.')

        self.client.post(confirm, {'verified': 'yes'})
        confirmation = ReturnConfirmation.objects.get(loan=self.loan)
        self.assertEqual(confirmation.inspection, self.inspection)
        self.assertEqual(confirmation.confirmed_by, self.reviewer)
        self.assertIsNotNone(confirmation.confirmed_at)
        self.assertEqual(confirmation.expected_quantities, {'mouse': 3})

        planned.quantity = 5
        planned.save(update_fields=['quantity'])
        later = ReturnInspection.objects.create(
            loan=self.loan, submitted_by=self.borrower, photo='returns/second.jpg',
            status=ReturnInspection.Status.ANALYZED,
        )
        self.client.post(reverse('confirm_return', kwargs={'pk': later.pk}), {'verified': 'yes'})
        self.assertEqual(ReturnConfirmation.objects.count(), 1)
        confirmation.refresh_from_db()
        self.assertEqual(confirmation.inspection, self.inspection)
        self.assertContains(self.client.get(detail), 'f2-reviewer')
        self.assertContains(self.client.get(detail), '누락 의심 1개')
        self.inspection.refresh_from_db()
        self.assertEqual(self.inspection.status, ReturnInspection.Status.ANALYZED)

    def test_matching_counts_and_manual_item_are_distinguished(self):
        LoanItem.objects.bulk_create([
            LoanItem(loan=self.loan, equipment='laptop', quantity=1),
            LoanItem(loan=self.loan, equipment='keyboard', quantity=1),
            LoanItem(loan=self.loan, equipment='mouse', quantity=2),
            LoanItem(loan=self.loan, equipment=LoanItem.VR_HEADSET, quantity=1),
        ])
        self.client.force_login(self.borrower)
        response = self.client.get(reverse('inspection_result_detail', kwargs={'pk': self.inspection.pk}))
        self.assertContains(response, '일치', count=3)
        self.assertContains(response, '>실물 확인<')
        self.assertContains(response, '읽은 등록 태그가 없습니다.')
        self.assertNotContains(response, '누락 의심')
        self.assertNotContains(response, '사진과 실물을 확인했습니다.')

    def test_confirmation_requires_staff_permission_and_valid_review(self):
        confirm = reverse('confirm_return', kwargs={'pk': self.inspection.pk})
        for user in (self.borrower, self.edge):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.post(confirm, {'verified': 'yes'}).status_code, 403)
        self.client.force_login(self.reviewer)
        self.assertEqual(self.client.get(confirm).status_code, 405)
        missing_plan = self.client.post(confirm, {'verified': 'yes'}, follow=True)
        self.assertContains(missing_plan, '예정 품목을 먼저 등록하세요.')

        LoanItem.objects.create(loan=self.loan, equipment='mouse', quantity=3)
        missing_check = self.client.post(confirm, follow=True)
        self.assertContains(missing_check, '확인란을 선택하세요.')

        pending = ReturnInspection.objects.create(
            loan=self.loan, submitted_by=self.borrower, photo='returns/pending.jpg',
        )
        incomplete = self.client.post(reverse('confirm_return', kwargs={'pk': pending.pk}),
                                      {'verified': 'yes'}, follow=True)
        self.assertContains(incomplete, '분석이 완료된 검수 건에서')
        self.assertFalse(ReturnConfirmation.objects.exists())

    def test_loan_items_can_be_entered_through_django_admin(self):
        self.client.force_login(get_user_model().objects.create_superuser(username='f2-loan-admin'))
        url = reverse('admin:blog_loan_change', args=[self.loan.pk])
        self.assertContains(self.client.get(url), 'items-0-quantity')
        response = self.client.post(url, {
            'number': self.loan.number, 'items-TOTAL_FORMS': 1, 'items-INITIAL_FORMS': 0,
            'items-MIN_NUM_FORMS': 0, 'items-MAX_NUM_FORMS': 1000,
            'items-0-equipment': 'mouse', 'items-0-quantity': 3, '_save': '1',
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.loan.items.get(equipment='mouse').quantity, 3)


class CheckoutInventoryTest(APITestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.borrower = users.create_user(username='inventory-borrower')
        cls.other = users.create_user(username='inventory-other')
        cls.edge = users.create_user(username='inventory-edge', is_staff=True)
        cls.reviewer = users.create_superuser(username='inventory-reviewer')
        cls.edge_token = Token.objects.create(user=cls.edge)

    def setUp(self):
        self.enterContext(override_settings(MEDIA_ROOT=self.enterContext(TemporaryDirectory())))

    def photo(self):
        image = BytesIO()
        Image.new('RGB', (8, 8), 'white').save(image, format='PNG')
        return SimpleUploadedFile('equipment.png', image.getvalue(), content_type='image/png')

    def submit(self, number=5716, operation='checkout', user=None):
        self.client.force_authenticate(user=user or self.borrower)
        return self.client.post(reverse(f'return-inspection-{operation}'),
                                {'loan': number, 'photo': self.photo()}, format='multipart')

    def analyze(self, pk, vr_tags=None, laptop_candidates=None):
        self.client.force_authenticate(user=None)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.edge_token.key}')
        claim = self.client.post(reverse('return-inspection-claim'))
        self.assertEqual(claim.data['id'], pk)
        detections = [
            {'label': 'mouse', 'confidence': 0.9, 'bbox': [0.1, 0.1, 0.3, 0.3]},
            {'label': 'mouse', 'confidence': 0.8, 'bbox': [0.6, 0.6, 0.8, 0.8]},
        ]
        payload = {'detections': json.dumps(detections), 'result_image': self.photo()}
        if vr_tags is not None:
            payload['vr_tags'] = json.dumps(vr_tags)
        if laptop_candidates is not None:
            payload['laptop_candidates'] = json.dumps(laptop_candidates)
        response = self.client.post(reverse('return-inspection-result', args=[pk]), payload, format='multipart')
        self.assertEqual(response.status_code, 200)
        self.client.credentials()
        return response

    def confirm(self, pk, mice=2, vr=0, user=None):
        self.client.force_authenticate(user=None)
        self.client.force_login(user or self.reviewer)
        return self.client.post(reverse('confirm_return', args=[pk]), {
            'verified': 'yes', 'mouse': mice, 'keyboard': 0, 'laptop': 0, 'vr_headset': vr,
        }, follow=True)

    def test_stock_changes_once_per_reviewed_checkout_and_return(self):
        def stock():
            return Inventory.objects.get(pk=1).available

        initial = {'laptop': 10, 'keyboard': 10, 'mouse': 10, 'vr_headset': 10}
        self.assertEqual(stock(), initial)
        checkout = self.submit()
        self.assertEqual(checkout.status_code, 201)
        self.assertEqual(checkout.data['operation'], 'checkout')
        self.assertEqual(self.submit(operation='list').data['code'][0], 'checkout_first')
        self.assertEqual(self.submit(user=self.other).data['code'][0], 'loan_number_in_use')
        self.assertEqual(self.submit(operation='list', user=self.other).data['code'][0], 'loan_not_found')
        pk = checkout.data['id']
        vr_tags = [{'asset_id': 'VR-01', 'bbox': [0.2, 0.6, 0.4, 0.8]}]
        self.analyze(pk, vr_tags)
        self.assertEqual(stock(), initial)
        self.assertEqual(self.confirm(pk, user=self.borrower).status_code, 403)
        self.client.force_login(self.reviewer)
        review = self.client.get(reverse('inspection_result_detail', args=[pk]))
        self.assertEqual(review.context['stock_form']['vr_headset'].value(), 1)
        self.assertContains(self.confirm(pk, vr=1), '대여 확정 수량')
        self.confirm(pk, mice=5, vr=0)
        self.assertEqual(stock(), {**initial, 'mouse': 8, 'vr_headset': 9})
        self.assertEqual(CheckoutConfirmation.objects.get().quantities, {'mouse': 2, 'vr_headset': 1})
        self.assertTrue(self.client.get(reverse('return-inspection-detail', args=[pk])).data['confirmed'])

        returned = self.submit(operation='list')
        self.assertEqual(returned.status_code, 201)
        self.assertEqual(returned.data['operation'], 'return')
        returned_pk = returned.data['id']
        self.analyze(returned_pk, vr_tags)
        detail = reverse('inspection_result_detail', args=[returned_pk])
        self.client.force_login(self.reviewer)
        self.assertContains(self.client.get(detail), '대여 사진과 동일한 VR 자산 태그')
        self.assertContains(self.confirm(returned_pk), '모두 반납해야 합니다.')
        self.assertEqual(stock()['mouse'], 8)
        self.assertFalse(ReturnConfirmation.objects.exists())
        self.assertContains(self.confirm(returned_pk, vr=1), '반납 확정')
        self.confirm(returned_pk, vr=1)
        self.assertEqual(stock(), initial)
        self.assertEqual(ReturnConfirmation.objects.count(), 1)
        self.assertTrue(self.client.get(reverse('return-inspection-detail', args=[returned_pk])).data['confirmed'])
        self.assertEqual(self.submit(operation='list').data['code'][0], 'loan_closed')
        response = self.client.get(reverse('return-inspection-inventory'))
        self.assertEqual(response.data, {'capacity': initial, 'available': initial})

    def test_checkout_cannot_spend_other_confirmed_loans_stock(self):
        first = self.submit(5801).data['id']
        second = self.submit(5802).data['id']
        self.analyze(first)
        self.analyze(second)
        self.confirm(first, mice=9)
        self.assertContains(self.confirm(second, mice=2), '가용 재고가 부족')
        self.assertEqual(Inventory.objects.get(pk=1).available['mouse'], 1)
        self.assertEqual(CheckoutConfirmation.objects.count(), 1)
        self.confirm(second, mice=1)
        self.assertEqual(Inventory.objects.get(pk=1).available['mouse'], 0)

    def test_manual_quantities_survive_analysis_and_require_admin_confirmation(self):
        checkout = self.submit()
        pk = checkout.data['id']
        edit = reverse('return-inspection-manual-quantities', args=[pk])
        self.assertTrue(checkout.data['can_edit_quantities'])
        self.client.force_authenticate(user=self.other)
        self.assertEqual(self.client.post(edit, {'quantities': {'laptop': 1}}, format='json').status_code, 404)
        self.client.force_authenticate(user=self.edge)
        self.assertEqual(self.client.post(edit, {'quantities': {'laptop': 1}}, format='json').status_code, 403)
        self.client.force_authenticate(user=self.borrower)
        for invalid in ({'unknown': 1}, {'laptop': -1}, {'laptop': 11}, {'laptop': 1.5}):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.client.post(edit, {'quantities': invalid}, format='json').status_code, 400)
        entered = {'laptop': 2, 'mouse': 0}
        response = self.client.post(edit, {'quantities': entered}, format='json')
        self.assertEqual(response.data['manual_quantities'], entered)
        candidate = {'label': 'laptop', 'confidence': 0.1165, 'bbox': [0.2, 0.2, 0.7, 0.7]}
        analyzed = self.analyze(pk, laptop_candidates=[candidate])
        self.assertEqual(analyzed.data['laptop_candidates'], [candidate])
        self.assertEqual(analyzed.data['detection_counts'], {'laptop': 0, 'keyboard': 0, 'mouse': 2})
        self.assertEqual(analyzed.data['manual_quantities'], entered)
        self.client.force_authenticate(user=self.borrower)
        response = self.client.post(edit, {'quantities': {'mouse': 1}}, format='json')
        self.assertEqual(response.data['manual_quantities'], {'mouse': 1})
        self.assertEqual(Inventory.objects.get(pk=1).available['mouse'], 10)

        self.client.force_authenticate(user=None)
        self.client.force_login(self.reviewer)
        detail = self.client.get(reverse('inspection_result_detail', args=[pk]))
        self.assertContains(detail, '노트북 후보')
        self.assertEqual(detail.context['stock_form']['laptop'].value(), 0)
        self.assertEqual(detail.context['stock_form']['mouse'].value(), 1)
        self.confirm(pk, mice=1)
        self.assertEqual(Inventory.objects.get(pk=1).available['mouse'], 9)
        self.assertEqual(Inventory.objects.get(pk=1).available['laptop'], 10)
        self.client.force_authenticate(user=self.borrower)
        self.assertEqual(self.client.post(edit, {'quantities': {}}, format='json').status_code, 409)

        returned = self.submit(operation='list').data['id']
        return_edit = reverse('return-inspection-manual-quantities', args=[returned])
        self.assertEqual(self.client.post(return_edit, {'quantities': {'mouse': 1}}, format='json').status_code, 200)
        self.analyze(returned)
        self.client.force_login(self.reviewer)
        detail = self.client.get(reverse('inspection_result_detail', args=[returned]))
        mouse = next(row for row in detail.context['comparison'] if row['label'] == '마우스')
        self.assertEqual((mouse['planned'], mouse['actual'], mouse['manual'], mouse['status']), (1, 2, 1, '일치'))


class PostModelTest(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="model_tester",
            password="test-password",
        )
        self.post = Post.objects.create(
            author=self.user,
            title="모델 테스트 게시물",
            text="Post 모델 자동 테스트",
        )

    def test_post_string_representation(self):
        self.assertEqual(str(self.post), "모델 테스트 게시물")

    def test_publish_sets_published_date(self):
        self.assertIsNone(self.post.published_date)

        self.post.publish()
        self.post.refresh_from_db()

        self.assertIsNotNone(self.post.published_date)
