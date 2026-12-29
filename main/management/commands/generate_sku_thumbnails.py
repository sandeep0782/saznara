import time

from django.core.management.base import BaseCommand
from main.models import SKU
from main.thumbnail_service import (
    generate_thumbnail,
    thumbnail_path,
    is_allowed_url,
)


class Command(BaseCommand):
    help = "Generate and cache optimized SKU image thumbnails"

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit",
            type=int,
            default=0,
            help="Maximum number of missing thumbnails to generate",
        )

    def handle(self, *args, **options):
        start = time.perf_counter()
        limit = options["limit"]

        urls = set()

        for images in SKU.objects.values_list(
            "image_urls", flat=True
        ).iterator(chunk_size=500):
            if isinstance(images, list):
                for url in images:
                    if isinstance(url, str) and is_allowed_url(url):
                        urls.add(url)

        cached = 0
        generated = 0
        failed = 0
        attempted = 0

        self.stdout.write(
            f"Unique eligible image URLs: {len(urls)}"
        )

        for url in sorted(urls):
            if thumbnail_path(url).is_file():
                cached += 1
                continue

            if limit and attempted >= limit:
                continue

            attempted += 1

            if generate_thumbnail(url):
                generated += 1
            else:
                failed += 1

            if attempted % 25 == 0:
                self.stdout.write(
                    f"Processed: {attempted} | "
                    f"Generated: {generated} | "
                    f"Failed: {failed}"
                )

            time.sleep(0.15)

        elapsed = time.perf_counter() - start

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS(
            "Thumbnail generation completed"
        ))
        self.stdout.write(f"Unique URLs: {len(urls)}")
        self.stdout.write(f"Already cached: {cached}")
        self.stdout.write(f"Newly generated: {generated}")
        self.stdout.write(f"Failed: {failed}")
        self.stdout.write(
            f"Remaining: {len(urls)-cached-generated}"
        )
        self.stdout.write(f"Duration: {elapsed:.2f} seconds")
