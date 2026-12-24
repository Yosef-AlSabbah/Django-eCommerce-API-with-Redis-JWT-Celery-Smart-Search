from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import Address, Profile, UserAccount


# Extend the base UserAdmin to customize for UserAccount
@admin.register(UserAccount)
class UserAccountAdmin(BaseUserAdmin):
    """
    Admin view for the UserAccount model with enhanced visibility and control over user details.
    """

    # Fields to display in the user list
    list_display = ('id', 'email', 'username', 'is_active', 'is_staff', 'date_joined')
    list_filter = ('is_active', 'is_staff', 'is_manager', 'is_admin')

    # Fields to enable search by email and username
    search_fields = ('email', 'username')

    # Fields layout in the detail view
    fieldsets = (
        (None, {'fields': ('email', 'username', 'password')}),
        (
            'Personal Info',
            {'fields': ('first_name', 'last_name', 'phone_number', 'phone_verified', 'bio', 'profile_image')},
        ),
        ('Permissions', {'fields': ('is_active', 'is_staff', 'is_superuser', 'is_manager', 'is_admin')}),
        ('Important dates', {'fields': ('last_login', 'date_joined')}),
        (
            'Advanced options',
            {
                'classes': ('collapse',),
                'fields': ('groups', 'user_permissions'),
            },
        ),
    )

    # Fields layout when creating a new user
    add_fieldsets = (
        (
            None,
            {
                'classes': ('wide',),
                'fields': (
                    'email',
                    'username',
                    'first_name',
                    'last_name',
                    'phone_number',
                    'password1',
                    'password2',
                    'is_active',
                    'is_staff',
                    'is_superuser',
                ),
            },
        ),
    )

    readonly_fields = ('date_joined', 'last_login')

    # Ensure email and username are used for logging in and user identification
    ordering = ('email',)

    # Who may do what follows the permissions of Django. Only superusers can hand out rights or
    # change other superusers. Otherwise staff could promote themselves.
    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if not request.user.is_superuser:
            fields = (*fields, 'is_staff', 'is_superuser', 'is_manager', 'is_admin', 'groups', 'user_permissions')
        return fields

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.is_superuser and not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.is_superuser and not request.user.is_superuser:
            return False
        return super().has_delete_permission(request, obj)


# Register the ProfileAdmin as well
@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    """
    Admin view for the Profile model with limited edit permissions.
    """

    list_display = ('user', 'balance', 'date_created')
    search_fields = ('user__username', 'user__email')  # Use 'username' and 'email' instead of 'name'

    readonly_fields = ('balance', 'date_created')  # Make balance and date_created read-only

    def has_change_permission(self, request, obj=None):
        """
        Allow profile creation but restrict editing after creation.
        """
        if obj is not None:
            return False  # Disable editing of existing profiles
        return True


@admin.register(Address)
class AddressAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'city', 'province', 'receiver_name')
    search_fields = ('user__username', 'user__email', 'city', 'receiver_name', 'postal_code')
    autocomplete_fields = ('user',)
