from io import BytesIO
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .models import Loan, Post, ReturnInspection


class ReturnInspectionAPITest(APITestCase):
    def setUp(self):
        media_root = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=media_root))
        self.user = get_user_model().objects.create_user(username='reviewer5716')
        self.token = Token.objects.create(user=self.user)
        self.loan = Loan.objects.create(number=5716)

    def test_upload_and_retrieve_a_pending_inspection(self):
        image = BytesIO()
        Image.new('RGB', (8, 8)).save(image, format='PNG')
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
        result = self.client.post(result_url, {
            'result_image': SimpleUploadedFile('result.png', image.getvalue(), content_type='image/png'),
            'detections': detection,
        }, format='multipart')
        self.assertEqual(result.status_code, status.HTTP_200_OK)
        self.assertEqual(result.data['id'], inspection.pk)
        self.assertEqual(result.data['status'], 'analyzed')
        self.assertEqual(result.data['detection_counts'], {'laptop': 0, 'keyboard': 0, 'mouse': 1})
        self.assertTrue(result.data['result_image'])

        self.client.credentials()
        self.client.force_login(self.user)
        web = self.client.get(reverse('inspection_result_detail', kwargs={'pk': inspection.pk}))
        self.assertContains(web, f'검수 ID <strong>{inspection.pk}</strong>')
        self.assertContains(web, '마우스 1개')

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
