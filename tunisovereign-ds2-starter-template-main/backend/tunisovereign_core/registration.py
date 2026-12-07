from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError

from rest_framework import generics, permissions, serializers

from .models import Municipality, StakeholderUser


class CitizenRegistrationSerializer(serializers.ModelSerializer):
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
    )

    municipality = serializers.PrimaryKeyRelatedField(
        queryset=Municipality.objects.all(),
        required=True,
        allow_null=False,
    )

    class Meta:
        model = StakeholderUser

        fields = [
            "id",
            "username",
            "email",
            "password",
            "municipality",
            "role",
        ]

        read_only_fields = ["id", "role"]

    def validate(self, attrs):
        candidate = StakeholderUser(
            username=attrs["username"],
            email=attrs.get("email", ""),
        )

        try:
            validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as error:
            raise serializers.ValidationError({
                "password": error.messages,
            })

        return attrs

    def create(self, validated_data):
        municipality = validated_data["municipality"]

        return StakeholderUser.objects.create_user(
            **validated_data,
            role=StakeholderUser.Role.COOP_MEMBER,
            governorate=municipality.governorate,
        )


class CitizenRegistrationView(generics.CreateAPIView):
    serializer_class = CitizenRegistrationSerializer
    permission_classes = [permissions.AllowAny]
    authentication_classes = []