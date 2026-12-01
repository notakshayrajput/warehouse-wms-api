from django.contrib.auth import authenticate
from django.contrib.auth.models import update_last_login
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import services
from accounts.models import User
from accounts.permissions import IsAdmin
from accounts.serializers import (
    LoginSerializer,
    SetPasswordSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
)

INVALID_LOGIN = {"detail": "Invalid username or password."}


class LoginView(APIView):
    authentication_classes: list = []  # a stale token header must not block logging in
    permission_classes = [AllowAny]

    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # ModelBackend returns None for inactive users, so they get the same message.
        user = authenticate(
            request,
            username=serializer.validated_data["username"],
            password=serializer.validated_data["password"],
        )
        if user is None:
            return Response(INVALID_LOGIN, status=status.HTTP_400_BAD_REQUEST)
        token, _ = Token.objects.get_or_create(user=user)
        update_last_login(None, user)
        return Response({"token": token.key, "user": UserSerializer(user).data})


class LogoutView(APIView):
    def post(self, request: Request) -> Response:
        Token.objects.filter(key=getattr(request.auth, "key", None)).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    def get(self, request: Request) -> Response:
        return Response(UserSerializer(request.user).data)


class UserListCreateView(APIView):
    permission_classes = [IsAdmin]

    def get(self, request: Request) -> Response:
        users = User.objects.order_by("username")
        return Response(UserSerializer(users, many=True).data)

    def post(self, request: Request) -> Response:
        serializer = UserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class UserDetailView(APIView):
    permission_classes = [IsAdmin]

    def get(self, request: Request, pk: int) -> Response:
        return Response(UserSerializer(get_object_or_404(User, pk=pk)).data)

    def patch(self, request: Request, pk: int) -> Response:
        target = get_object_or_404(User, pk=pk)
        serializer = UserUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        user = services.update_user(request.user, target, dict(serializer.validated_data))
        return Response(UserSerializer(user).data)

    def delete(self, request: Request, pk: int) -> Response:
        """Soft delete: the account is deactivated, never removed (keeps audit history)."""
        target = get_object_or_404(User, pk=pk)
        services.deactivate_user(request.user, target)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SetPasswordView(APIView):
    permission_classes = [IsAdmin]

    def post(self, request: Request, pk: int) -> Response:
        target = get_object_or_404(User, pk=pk)
        serializer = SetPasswordSerializer(data=request.data, context={"user": target})
        serializer.is_valid(raise_exception=True)
        services.set_password(target, serializer.validated_data["password"])
        return Response(status=status.HTTP_204_NO_CONTENT)
