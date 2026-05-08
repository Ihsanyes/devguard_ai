from pathlib import Path

from django_intelligence.auth_checker import DjangoAuthChecker
from django_intelligence.queryset_checker import DjangoQuerysetChecker
from django_intelligence.serializer_checker import DjangoSerializerChecker


def test_raw_sql_detection() -> None:
    checker = DjangoQuerysetChecker()
    issues = checker.analyze(Path("views.py"), 'User.objects.raw(f"select * from users where id={id}")', Path("."))

    assert issues
    assert issues[0].issue_type == "Possible SQL injection"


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

