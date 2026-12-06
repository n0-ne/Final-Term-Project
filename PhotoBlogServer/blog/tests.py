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


class PostAPITest(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="api_tester",
            password="test-password",
        )
        self.post = Post.objects.create(
            author=self.user,
            title="API GET 테스트 게시물",
            text="JSON Array 응답 자동 검증",
            published_date=timezone.now(),
        )
        self.list_url = reverse("post-list")

    def test_get_post_list_returns_json_array(self):
        response = self.client.get(
            self.list_url,
            HTTP_ACCEPT="application/json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsInstance(response.data, list)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["title"], self.post.title)
        self.assertEqual(response.data[0]["text"], self.post.text)
        self.assertIn("image", response.data[0])

    def test_create_post_through_api(self):
        payload = {
            "author": self.user.pk,
            "title": "API POST 자동 테스트",
            "text": "DRF 테스트 클라이언트로 생성한 게시물",
        }

        response = self.client.post(
            self.list_url,
            payload,
            format="json",
            HTTP_ACCEPT="application/json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Post.objects.count(), 2)
        self.assertEqual(response.data["title"], payload["title"])
        self.assertTrue(
            Post.objects.filter(title=payload["title"]).exists()
        )

    def test_filter_posts_by_title_query(self):
        Post.objects.create(
            author=self.user,
            title="검색 대상 은하 이미지",
            text="제목 검색 API 자동 테스트",
            published_date=timezone.now(),
        )

        response = self.client.get(
            self.list_url,
            {"q": "은하"},
            HTTP_ACCEPT="application/json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["title"], "검색 대상 은하 이미지")

    def test_acknowledgement_fields_are_read_only(self):
        detail_url = reverse(
            "post-detail",
            kwargs={"pk": self.post.pk},
        )

        response = self.client.patch(
            detail_url,
            {
                "acknowledged": True,
                "acknowledged_by": self.user.pk,
                "acknowledged_at": timezone.now().isoformat(),
            },
            format="json",
            HTTP_ACCEPT="application/json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.post.refresh_from_db()
        self.assertFalse(self.post.acknowledged)
        self.assertIsNone(self.post.acknowledged_by)
        self.assertIsNone(self.post.acknowledged_at)

class PostAcknowledgementTest(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="acknowledger",
            password="test-password",
        )
        self.other_user = get_user_model().objects.create_user(
            username="other_acknowledger",
            password="test-password",
        )
        self.post = Post.objects.create(
            author=self.user,
            title="확인 상태 테스트 게시물",
            text="서버 권한 연동 자동 테스트",
            published_date=timezone.now(),
        )
        self.acknowledge_url = reverse(
            "post_acknowledge",
            kwargs={"pk": self.post.pk},
        )

    def test_anonymous_user_cannot_acknowledge(self):
        response = self.client.post(
            self.acknowledge_url,
        )

        self.assertEqual(response.status_code, 403)

        self.post.refresh_from_db()
        self.assertFalse(self.post.acknowledged)
        self.assertIsNone(self.post.acknowledged_by)
        self.assertIsNone(self.post.acknowledged_at)

    def test_authenticated_user_can_acknowledge(self):
        self.client.force_login(self.user)

        response = self.client.post(
            self.acknowledge_url,
        )

        self.assertRedirects(
            response,
            reverse(
                "post_detail",
                kwargs={"pk": self.post.pk},
            ),
        )

        self.post.refresh_from_db()
        self.assertTrue(self.post.acknowledged)
        self.assertEqual(
            self.post.acknowledged_by,
            self.user,
        )
        self.assertIsNotNone(
            self.post.acknowledged_at,
        )

    def test_repeated_request_preserves_first_acknowledgement(self):
        self.client.force_login(self.user)
        self.client.post(self.acknowledge_url)

        self.post.refresh_from_db()
        first_user = self.post.acknowledged_by
        first_time = self.post.acknowledged_at

        self.client.force_login(self.other_user)
        self.client.post(self.acknowledge_url)

        self.post.refresh_from_db()
        self.assertEqual(
            self.post.acknowledged_by,
            first_user,
        )
        self.assertEqual(
            self.post.acknowledged_at,
            first_time,
        )
