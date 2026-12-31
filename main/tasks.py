from celery import shared_task

from .models import SKU, SKUVideo


@shared_task
def generate_sku_video(sku_id):
    try:
        sku = SKU.objects.get(pk=sku_id)

        video, _ = SKUVideo.objects.get_or_create(sku=sku)

        video.status = "generating"
        video.error_message = None
        video.save(
            update_fields=[
                "status",
                "error_message",
                "updated_at",
            ]
        )

        # We will add Gemini/Veo generation here next.
        print(f"Starting video generation for SKU: {sku.sku}")

        return {
            "success": True,
            "sku_id": sku_id,
            "sku": sku.sku,
        }

    except SKU.DoesNotExist:
        return {
            "success": False,
            "error": f"SKU {sku_id} does not exist",
        }

    except Exception as e:
        try:
            video = SKUVideo.objects.get(sku_id=sku_id)
            video.status = "failed"
            video.error_message = str(e)
            video.save(
                update_fields=[
                    "status",
                    "error_message",
                    "updated_at",
                ]
            )
        except Exception:
            pass

        raise


@shared_task(name="main.tasks.octo_health_check")
def octo_health_check():
    from django.utils import timezone

    return {
        "success": True,
        "service": "OCTO",
        "component": "background_worker",
        "status": "healthy",
        "timestamp": timezone.now().isoformat(),
    }



from celery import shared_task


@shared_task(
    bind=True,
    name="main.tasks.octo_execute_report",
    ignore_result=False,
)
def octo_execute_report(self, run_id):

    import logging

    from main.services.octo_sync_execution import (
        start_dispatched_report,
    )

    from main.services.octo_report_execution import (
        execute_bound_report,
    )

    from main.services.octo_sync_retry import (
        fail_sync_run,
    )

    from main.services.octo_worker_errors import (
        classify_worker_error,
    )

    logger = logging.getLogger(__name__)

    worker_id = self.request.id

    run = start_dispatched_report(
        run_id=run_id,
        worker_id=worker_id,
    )

    try:

        return execute_bound_report(
            run_id=run_id,
            worker_id=worker_id,
            attempt=run.attempt,
        )

    except Exception as error:

        logger.exception(
            "OCTO bound report execution failed"
        )

        fail_sync_run(
            run_id=run_id,
            worker_id=worker_id,
            attempt=run.attempt,
            error_code=classify_worker_error(error),
        )

        raise



@shared_task(
    name="main.tasks.octo_dispatch_reports",
    ignore_result=False,
)
def octo_dispatch_reports():

    from main.services.octo_report_dispatcher import (
        dispatch_report_jobs,
    )

    return dispatch_report_jobs(limit=25)
