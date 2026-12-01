from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe


def studio_navigation(request):
    return {"studio_visible": settings.BELLETTI_STUDIO_ENABLED and request.user.is_staff}


@never_cache
@require_safe
@login_required
def studio(request):
    if not settings.BELLETTI_STUDIO_ENABLED:
        raise Http404
    if not request.user.is_staff:
        raise PermissionDenied
    return render(request, "studio/editor.html")
