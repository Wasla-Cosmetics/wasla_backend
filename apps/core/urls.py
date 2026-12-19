from django.urls import path

from apps.core.views import ContactMessageCreateView, NewsletterSubscribeView

urlpatterns = [
    path("newsletter/", NewsletterSubscribeView.as_view(), name="newsletter"),
    path("contact/", ContactMessageCreateView.as_view(), name="contact"),
]
