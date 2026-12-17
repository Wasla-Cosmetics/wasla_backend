from typing import Any

from rest_framework import permissions
from rest_framework.request import Request
from rest_framework.views import APIView


class IsAdminOrReadOnly(permissions.BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        if request.method in permissions.SAFE_METHODS:
            return True
        return bool(getattr(request.user, "is_staff", False))


class IsReviewOwnerOrAdminOrReadOnly(permissions.BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        if request.method in permissions.SAFE_METHODS:
            return True
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request: Request, view: APIView, obj: Any) -> bool:
        if request.method in permissions.SAFE_METHODS:
            return True
        permission = (
            "catalog.delete_productreview"
            if request.method == "DELETE"
            else "catalog.change_productreview"
        )
        return bool(
            request.user
            and (
                obj.user == request.user
                or (request.user.is_staff and request.user.has_perm(permission))
            )
        )


class CatalogModelPermissionsOrReadOnly(permissions.DjangoModelPermissions):
    def has_permission(self, request: Request, view: APIView) -> bool:
        if request.method in permissions.SAFE_METHODS:
            return True
        if not (
            getattr(request.user, "is_authenticated", False)
            and getattr(request.user, "is_staff", False)
        ):
            return False
        return super().has_permission(request, view)


class DjangoModelPermissionsWithView(permissions.DjangoModelPermissions):
    perms_map = {
        **permissions.DjangoModelPermissions.perms_map,
        "GET": ["%(app_label)s.view_%(model_name)s"],
    }

    def has_permission(self, request: Request, view: APIView) -> bool:
        if not getattr(request.user, "is_staff", False):
            return False
        return super().has_permission(request, view)
