from pathlib import Path

from django_intelligence.auth_checker import DjangoAuthChecker
from django_intelligence.permission_checker import DjangoPermissionChecker
from django_intelligence.queryset_checker import DjangoQuerysetChecker
from django_intelligence.serializer_checker import DjangoSerializerChecker


def test_raw_sql_detection() -> None:
    checker = DjangoQuerysetChecker()
    issues = checker.analyze(
        Path("views.py"),
        'User.objects.raw(f"select * from users where id={id}")',
        Path("."),
    )

    assert issues
    assert issues[0].issue_type == "Possible SQL injection"


def test_raw_sql_detection_follows_cursor_alias_and_interpolated_sql() -> None:
    checker = DjangoQuerysetChecker()
    code = """
def find_user(user_id):
    with connection.cursor() as db_cursor:
        sql = f"select * from users where id={user_id}"
        db_cursor.execute(sql)
"""
    issues = checker.analyze(Path("views.py"), code, Path("."))

    assert issues
    assert issues[0].severity.value == "HIGH"


def test_n_plus_one_detection_ignores_nested_function_definitions() -> None:
    checker = DjangoQuerysetChecker()
    code = """
def view(users):
    for user in users:
        def load_later():
            return Order.objects.filter(user=user)
"""
    issues = checker.analyze(Path("views.py"), code, Path("."))

    assert not issues


def test_serializer_all_fields_detection() -> None:
    checker = DjangoSerializerChecker()
    code = """
from rest_framework import serializers

class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = "__all__"
"""
    issues = checker.analyze(Path("serializers.py"), code, Path("."))

    assert issues
    assert "exposes all" in issues[0].message


def test_serializer_all_fields_only_flags_model_serializer_meta() -> None:
    checker = DjangoSerializerChecker()
    code = """
class PlainSchema:
    fields = "__all__"

class UserSerializer(serializers.Serializer):
    class Meta:
        fields = "__all__"
"""
    issues = checker.analyze(Path("serializers.py"), code, Path("."))

    assert not issues


def test_allow_any_mutating_detection() -> None:
    checker = DjangoAuthChecker()
    code = """
class CreateThing(APIView):
    permission_classes = [AllowAny]
    def post(self, request):
        pass
"""
    issues = checker.analyze(Path("views.py"), code, Path("."))

    assert issues
    assert issues[0].severity.value == "HIGH"


def test_csrf_exempt_alias_detection() -> None:
    checker = DjangoAuthChecker()
    code = """
from django.views.decorators.csrf import csrf_exempt as skip_csrf

@skip_csrf
def webhook(request):
    pass
"""
    issues = checker.analyze(Path("views.py"), code, Path("."))

    assert issues
    assert issues[0].issue_type == "CSRF protection disabled"


def test_allow_any_read_only_view_is_not_flagged_as_unsafe_write() -> None:
    checker = DjangoAuthChecker()
    code = """
class ListThings(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        pass
"""
    issues = checker.analyze(Path("views.py"), code, Path("."))

    assert not issues


def test_permission_checker_reports_missing_policy_per_view_class() -> None:
    checker = DjangoPermissionChecker()
    code = """
class PublicView(APIView):
    permission_classes = [AllowAny]

class PrivateView(APIView):
    def get(self, request):
        pass
"""
    issues = checker.analyze(Path("views.py"), code, Path("."))

    assert len(issues) == 1
    assert issues[0].line == 5
