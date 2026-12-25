from django.urls import reverse
from djoser.email import ActivationEmail


class CustomActivationEmail(ActivationEmail):
    template_name = 'djoser/email/activation.html'

    def get_context_data(self):
        # The domain comes from the DOMAIN setting and the protocol from the request.
        context = super().get_context_data()
        path = reverse('activate-direct', args=[context['uid'], context['token']])
        context['activation_url'] = f"{context['protocol']}://{context['domain']}{path}"
        return context
