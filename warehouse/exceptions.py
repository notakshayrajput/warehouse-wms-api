from rest_framework import status
from rest_framework.exceptions import APIException


class Conflict(APIException):
    """Business-rule conflict with the current warehouse state (HTTP 409)."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "The request conflicts with the current warehouse state."
    default_code = "conflict"
