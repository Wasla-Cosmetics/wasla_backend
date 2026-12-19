from typing import Any, Protocol, cast

from modeltranslation.translator import translator
from modeltranslation.utils import get_translation_fields
from rest_framework import serializers

from apps.core.models import ContactMessage, NewsletterSubscriber


class TranslationOptionsProtocol(Protocol):
    fields: tuple[str, ...]


class AllLanguagesModelSerializer(serializers.ModelSerializer):
    all_languages_header_value = "all"

    @classmethod
    def wants_all_languages(cls, request: Any) -> bool:
        accept_language = request.headers.get("Accept-Language", "")
        return accept_language.strip().lower() == cls.all_languages_header_value

    def get_field_names(self, declared_fields: Any, model_info: Any) -> list[str]:
        field_names = list(super().get_field_names(declared_fields, model_info))
        if not self._should_include_all_languages():
            return field_names

        translation_options = cast(
            TranslationOptionsProtocol,
            translator.get_options_for_model(self.Meta.model),
        )
        for field_name in get_translation_fields(*translation_options.fields):
            if field_name not in field_names:
                field_names.append(field_name)

        return field_names

    def _should_include_all_languages(self) -> bool:
        if self.context.get("include_all_languages"):
            return True

        request = self.context.get("request")
        view = self.context.get("view")
        if request is None or getattr(view, "action", None) != "list":
            return False

        return self.wants_all_languages(request)


class NewsletterSubscriberSerializer(serializers.ModelSerializer):
    class Meta:
        model = NewsletterSubscriber
        fields = ["email", "is_active"]
        read_only_fields = ["is_active"]
        extra_kwargs: dict[str, dict[str, object]] = {"email": {"validators": []}}

    def validate_email(self, value: str) -> str:
        return value.strip().lower()

    def create(self, validated_data: dict[str, Any]) -> NewsletterSubscriber:
        subscriber, created = NewsletterSubscriber.objects.get_or_create(
            email=validated_data["email"],
            defaults={"is_active": True},
        )
        if not created and not subscriber.is_active:
            subscriber.is_active = True
            subscriber.save(update_fields=["is_active", "updated_at"])
        subscriber.created = created  # type: ignore[attr-defined]
        return subscriber


class ContactMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContactMessage
        fields = [
            "id",
            "name",
            "email",
            "phone",
            "subject",
            "message",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate_email(self, value: str) -> str:
        return value.strip().lower()
