from django.db import transaction
from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.responses import build_response
from apps.core.serializers import (
    ContactMessageSerializer,
    NewsletterSubscriberSerializer,
)
from apps.core.throttles import PublicFormIPThrottle


class NewsletterSubscribeView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [PublicFormIPThrottle]

    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = NewsletterSubscriberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        subscriber = serializer.save()
        created = bool(getattr(subscriber, "created", False))
        response = build_response(
            status_code=(status.HTTP_201_CREATED if created else status.HTTP_200_OK),
            message=_("Subscribed successfully"),
            data=NewsletterSubscriberSerializer(subscriber).data,
        )
        return Response(response, status=response["status"])


class ContactMessageCreateView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [PublicFormIPThrottle]

    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = ContactMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = serializer.save()
        response = build_response(
            status_code=status.HTTP_201_CREATED,
            message=_("Message sent successfully"),
            data=ContactMessageSerializer(message).data,
        )
        return Response(response, status=response["status"])
