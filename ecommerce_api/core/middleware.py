from django.http import JsonResponse


class LivenessMiddleware:
    """
    Answer `/health/live/` as long as the process can handle requests.

    It comes first, so that container health checks need neither HTTPS nor an entry in ALLOWED_HOSTS.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == '/health/live/':
            return JsonResponse({'status': 'ok'})
        return self.get_response(request)
