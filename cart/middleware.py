class CartSessionMiddleware:
    """
    Give every client of the cart a session, so that the cart also works without an account.
    The key is sent in the session cookie only.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if '/cart/' in request.path and not request.session.session_key:
            request.session.create()
        return self.get_response(request)
