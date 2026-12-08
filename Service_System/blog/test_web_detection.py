from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .models import Loan, ReturnInspection


class WebDetectionTest(TestCase):
    def setUp(self):
        media = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=media))
        self.owner = get_user_model().objects.create_user(username='owner5716')
        self.loan = Loan.objects.create(number=5716, borrower=self.owner)
        image = BytesIO()
        Image.new('RGB', (12, 12)).save(image, format='JPEG')
        self.photo = image.getvalue()
        self.inspection = self.create_inspection()
        self.detail = reverse('inspection_result_detail', args=[self.inspection.pk])
        self.detect = reverse('detect_inspection', args=[self.inspection.pk])

    def create_inspection(self):
        return ReturnInspection.objects.create(
            loan=self.loan, submitted_by=self.owner,
            photo=SimpleUploadedFile('photo.jpg', self.photo, content_type='image/jpeg'),
        )

    def test_only_authorized_post_runs_detection_and_updates_the_selected_id(self):
        other = get_user_model().objects.create_user(username='other')
        browser = Client(enforce_csrf_checks=True)
        self.assertEqual(self.client.post(self.detect).status_code, 302)
        self.assertEqual(browser.post(self.detect).status_code, 403)
        browser.force_login(self.owner)
        page = browser.get(self.detail)
        self.assertContains(page, self.detect)
        token = browser.cookies['csrftoken'].value
        self.assertEqual(browser.get(self.detect).status_code, 405)
        self.assertEqual(browser.post(self.detect).status_code, 403)

        self.client.force_login(other)
        self.assertEqual(self.client.post(self.detect).status_code, 404)
        earlier = self.inspection
        selected = self.create_inspection()
        detect = reverse('detect_inspection', args=[selected.pk])
        detail = reverse('inspection_result_detail', args=[selected.pk])
        box = [0.1, 0.2, 0.6, 0.8]
        with patch('blog.views.analyze', return_value=(
            [{'label': 'keyboard', 'confidence': 0.9, 'bbox': box}],
            [], [{'asset_id': 'VR-01', 'bbox': box}], self.photo,
        )) as analyze:
            self.assertRedirects(browser.post(detect, headers={'X-CSRFToken': token}), detail)
            self.assertRedirects(browser.post(detect, headers={'X-CSRFToken': token}), detail)
            analyze.assert_called_once()
        earlier.refresh_from_db()
        self.assertEqual(earlier.status, ReturnInspection.Status.PENDING)
        self.assertNotContains(browser.get(detail), detect)
        self.assertContains(browser.get(detail), 'VR-01')
        self.client.force_login(self.owner)
        api_detail = reverse('return-inspection-detail', args=[selected.pk])
        api = self.client.get(api_detail).json()
        self.assertEqual(api['status'], ReturnInspection.Status.ANALYZED)
        self.assertEqual(api['detection_counts']['keyboard'], 1)
        self.assertEqual(api['vr_tags'][0]['asset_id'], 'VR-01')
        self.assertTrue(api['result_image'])

    def test_failed_attempt_can_be_retried_without_taking_an_active_edge_claim(self):
        self.client.force_login(self.owner)
        edge = get_user_model().objects.create_user(username='edge', is_staff=True)
        inspections = ReturnInspection.objects.filter(pk=self.inspection.pk)
        inspections.update(status=ReturnInspection.Status.PROCESSING, claimed_by=edge)
        with patch('blog.views.analyze', side_effect=OSError) as analyze:
            self.assertRedirects(self.client.post(self.detect), self.detail)
            analyze.assert_not_called()
            inspections.update(claimed_by=None, web_analysis_started_at=timezone.now() - timedelta(minutes=6))
            with self.assertLogs('blog.views', level='ERROR'):
                self.assertContains(self.client.post(self.detect, follow=True), '다시 시도하세요.')
            analyze.assert_called_once()
        inspection = inspections.get()
        self.assertEqual(inspection.status, ReturnInspection.Status.PENDING)
        self.assertIsNone(inspection.web_analysis_started_at)
        self.assertContains(self.client.get(self.detail), self.detect)
