"""
Validation for buyer-uploaded video — today, only the unboxing video that the
Refund Policy makes compulsory for a damaged- or wrong-goods claim.

Unlike images (see core/utils/images.py) we cannot re-encode our way out of an
oversized file: shrinking video server-side needs ffmpeg, which this service
does not ship. So the limit is a hard one, and the claim form offers a link
field alongside the upload for anything bigger.
"""

import os

from django.core.exceptions import ValidationError
from django.template.defaultfilters import filesizeformat

# Cloudinary's free tier refuses a video upload above 100 MB, and our upload
# call is bounded at 180s (core/storage.VIDEO_UPLOAD_TIMEOUT_SECONDS), which a
# 100 MB push from a phone would not finish anyway. 64 MB comfortably holds the
# 30–90 second continuous clip the policy actually asks for.
MAX_VIDEO_BYTES = 64 * 1024 * 1024

# What phones record and browsers can play back for the reviewing admin.
ALLOWED_VIDEO_EXTENSIONS = {'.mp4', '.mov', '.m4v', '.webm', '.3gp', '.avi', '.mkv'}


def validate_unboxing_video(value):
    """Reject anything that is not a plausible, in-budget video file."""
    name = (getattr(value, 'name', '') or '').lower()
    ext  = os.path.splitext(name)[1]
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise ValidationError(
            'Upload a video file (%(allowed)s). "%(ext)s" is not one.',
            params={
                'allowed': ', '.join(sorted(ALLOWED_VIDEO_EXTENSIONS)),
                'ext': ext or name or 'unknown',
            },
        )

    size = getattr(value, 'size', None)
    if size and size > MAX_VIDEO_BYTES:
        raise ValidationError(
            'This video is %(size)s. The limit is %(limit)s — trim the clip, '
            'record at a lower resolution, or paste a share link to it instead.',
            params={
                'size': filesizeformat(size),
                'limit': filesizeformat(MAX_VIDEO_BYTES),
            },
        )
