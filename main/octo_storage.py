from django.core.files.storage import FileSystemStorage, storages


class OctoPrivateStorage(FileSystemStorage):

    def url(self, name):
        raise ValueError("OCTO reports have no public URL.")


def get_octo_storage():
    return storages["octo_private"]
