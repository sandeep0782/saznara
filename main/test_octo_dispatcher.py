
from django.test import TestCase
from unittest.mock import patch

from main.models import (
    OctoSyncRun,
    OctoSyncLock,
    OctoSyncReportBinding,
)

from main.services.octo_report_dispatcher import (
    dispatch_report_jobs,
)

from main.tasks import (
    octo_dispatch_reports,
    octo_execute_report,
)


class OctoDispatcherTests(TestCase):

    def test_empty_dispatcher(self):

        result = dispatch_report_jobs()

        self.assertEqual(result, {
            "requeued": 0,
            "dispatched": 0,
            "skipped": 0,
            "errors": 0,
        })

    def test_empty_dispatcher_does_not_publish(self):

        with patch.object(
            octo_execute_report,
            "apply_async",
        ) as publish:

            dispatch_report_jobs()

            publish.assert_not_called()

    def test_invalid_dispatch_limits(self):

        for limit in (0, -1, 101, True, None):

            with self.subTest(limit=limit):

                with self.assertRaises(ValueError):

                    dispatch_report_jobs(limit=limit)

    def test_dispatcher_task_execution(self):

        result = octo_dispatch_reports.run()

        self.assertEqual(result["errors"], 0)
        self.assertEqual(result["dispatched"], 0)

    def test_dispatcher_preserves_empty_database(self):

        dispatch_report_jobs()

        self.assertEqual(OctoSyncRun.objects.count(), 0)
        self.assertEqual(OctoSyncLock.objects.count(), 0)
        self.assertEqual(
            OctoSyncReportBinding.objects.count(), 0
        )
