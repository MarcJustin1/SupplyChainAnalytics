"""SHA-256 fingerprints without materializing entire files or CSV strings."""
import hashlib
from pathlib import Path


def file_sha256(path):
    """Hash source bytes in bounded blocks."""
    with Path(path).open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def frame_sha256(frame, *, index=False):
    """Hash the same UTF-8 CSV representation used by the audit manifests."""
    digest = hashlib.sha256()

    class HashWriter:
        def write(self, text):
            digest.update(text.encode('utf-8'))
            return len(text)

    frame.to_csv(HashWriter(), index=index)
    return digest.hexdigest()
