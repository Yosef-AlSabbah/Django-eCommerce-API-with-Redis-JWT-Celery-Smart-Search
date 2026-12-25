from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import Address, Profile

User = get_user_model()


class UserProfileSerializer(serializers.ModelSerializer):
    """Serializer for handling the current user's profile, combining User and Profile fields."""

    # Serialize fields from the User model directly
    first_name = serializers.CharField(source="user.first_name", required=False)
    last_name = serializers.CharField(source="user.last_name", required=False)
    email = serializers.EmailField(source="user.email", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)
    password = serializers.CharField(write_only=True, required=True, source="user.password")
    current_password = serializers.CharField(
        write_only=True, required=False, help_text="Needed to change the password."
    )
    phone_number = serializers.CharField(source="user.phone_number", required=False, allow_blank=True, allow_null=True)

    phone_verified = serializers.BooleanField(source="user.phone_verified", read_only=True)

    # Fields from the Profile model
    profile_pic = serializers.ImageField(
        required=False,
        help_text="Upload a profile picture (max size 2MB).",
        use_url=True,
    )

    class Meta:
        model = Profile
        fields = [
            "username",
            "email",
            "password",
            "current_password",
            "first_name",
            "last_name",
            "phone_number",
            "phone_verified",
            "profile_pic",
        ]

    def validate_profile_pic(self, value):
        """Validate that the uploaded profile picture does not exceed 2MB."""
        if value and value.size > 2 * 1024 * 1024:
            raise serializers.ValidationError("Profile picture size should not exceed 2MB.")
        return value

    def validate_phone_number(self, value):
        """
        Validate the phone number format.
        """
        if not value:
            return None  # Removes the number. An empty string would have to be unique.

        User._meta.get_field("phone_number").run_validators(value)
        if User.objects.filter(phone_number=value).exclude(pk=self.context["request"].user.pk).exists():
            raise serializers.ValidationError("A user with this phone number already exists.")
        return value

    def validate_password(self, value):
        validate_password(value, self.context["request"].user)
        return value

    def validate(self, data):
        """A new password needs the current one, so that a stolen session is not enough to take over an account."""
        current = data.pop("current_password", None)
        user = self.context["request"].user
        password = data.get("user", {}).get("password")
        # Accounts that were created with a one-time code or with Google have no password yet.
        if password and user.has_usable_password() and not user.check_password(password):
            if current is None:
                raise serializers.ValidationError({"current_password": "Please enter your current password."})
            if not user.check_password(current):
                raise serializers.ValidationError({"current_password": "The current password is wrong."})
        return data

    def update(self, instance, validated_data):
        """Update the user's profile and associated user fields."""
        user_data = validated_data.pop("user", {})
        profile_pic = validated_data.pop("profile_pic", None)

        # Update User fields
        user = self.context["request"].user
        if "phone_number" in user_data and user_data["phone_number"] != user.phone_number:
            user.phone_verified = False
        for attr, value in user_data.items():
            if attr == "password":
                user.set_password(value)
            else:
                setattr(user, attr, value)
        user.save()

        # Update Profile fields
        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        if profile_pic:
            instance.profile_pic = profile_pic

        instance.save()
        return instance


class RefreshTokenSerializer(serializers.Serializer):
    refresh = serializers.CharField(required=True, help_text="Refresh token to be blacklisted")


class AddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = Address
        fields = [
            'id',
            'province',
            'city',
            'city_code',
            'postal_code',
            'full_address',
            'receiver_name',
            'receiver_phone',
        ]
