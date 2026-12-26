import base64
import logging

from allauth.account.models import EmailAddress
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from allauth.socialaccount.models import SocialAccount, SocialApp
from allauth.socialaccount.providers.base.constants import AuthProcess
from allauth.socialaccount.signals import social_account_updated
from django.core.files.base import ContentFile
from django.db import transaction
from django.dispatch import receiver

from identity_providers.models import (
    IdentityProviderAccountLinking,
    IdentityProviderUserLog,
)
from rbac.models import RBACGroup, RBACMembership
from users.models import (
    CONFLICT_EMAIL_DOMAIN,
    User,
    conflict_email,
    unique_username,
    username_from_identity,
)


class SAMLAccountAdapter(DefaultSocialAccountAdapter):
    def is_open_for_signup(self, request, socialaccount):
        return True

    def pre_social_login(self, request, sociallogin):
        # connect attaches the login to the signed-in user and redirect signs nobody in, so only a login may take over an account
        if not sociallogin.is_existing and sociallogin.state.get("process") not in (AuthProcess.CONNECT, AuthProcess.REDIRECT):
            link_or_prepare_account(request, sociallogin)
        return super().pre_social_login(request, sociallogin)

    def populate_user(self, request, sociallogin, data):
        user = sociallogin.user
        user.username = username_from_identity(sociallogin.account.uid or "")
        for item in ["name", "first_name", "last_name"]:
            if data.get(item):
                setattr(user, item, data[item])
        sociallogin.data = data
        # User is not retrieved through DB. Id is None.

        return user

    def save_user(self, request, sociallogin, form=None):
        user = super().save_user(request, sociallogin, form)
        # Runs after new user is created
        perform_user_actions(user, sociallogin.account)
        return user


def link_or_prepare_account(request, sociallogin):
    """Decide a first login by the provider's account linking policy.

    With "Don't match" (the default) nothing changes. Otherwise the login is connected to the
    existing account the policy picks, or the new account it would create is given a free
    username, and a reserved address when its email is taken, so signing up never stops at
    "email already exists".
    """
    provider = sociallogin.account.provider
    social_app = SocialApp.objects.filter(provider_id=provider).first() or SocialApp.objects.filter(provider=provider).first()
    policy = getattr(social_app, "account_linking", None) or IdentityProviderAccountLinking()
    if policy.account_match_by == "none":
        return
    new_user = sociallogin.user
    email = next((address.email for address in sociallogin.email_addresses), "") or new_user.email
    with transaction.atomic():
        user = User.account_to_link(policy, email, new_user.username, SocialAccount.objects.filter(provider=provider))
        if user is not None:
            sociallogin.connect(request, user)
    if user is not None:
        # save_user does this for a new account; the social_account_updated signal only fires from the next login on
        perform_user_actions(user, sociallogin.account, sociallogin.data)
        return
    if new_user.username and User.objects.filter(username__iexact=new_user.username).exists():
        new_user.username = unique_username(new_user.username)
    if email and User.objects.filter(email__iexact=email).exists():
        new_user.email = conflict_email(new_user.username or "user")
        sociallogin.email_addresses = [EmailAddress(email=new_user.email, verified=False, primary=True)]


@receiver(social_account_updated)
def social_account_updated(sender, request, sociallogin, **kwargs):
    # Runs after existing user is updated
    user = sociallogin.user
    # data is there due to populate_user
    common_fields = sociallogin.data
    perform_user_actions(user, sociallogin.account, common_fields)


def perform_user_actions(user, social_account, common_fields=None):
    # common_fields is data already mapped to the attributes we want
    if common_fields:
        # check the following fields, if they are updated from the IDP side, update
        # the user object too
        fields_to_update = []
        for item in ["name", "first_name", "last_name", "email"]:
            if item == "email" and user.email.endswith(f"@{CONFLICT_EMAIL_DOMAIN}"):
                # the address another account holds stays with it
                continue
            if common_fields.get(item) and common_fields[item] != getattr(user, item):
                setattr(user, item, common_fields[item])
                fields_to_update.append(item)
        if fields_to_update:
            user.save(update_fields=fields_to_update)

    # extra_data is the plain response from SAML provider

    extra_data = social_account.extra_data
    # there's no FK from Social Account to Social App
    social_app = SocialApp.objects.filter(provider_id=social_account.provider).first()
    saml_configuration = None
    if social_app:
        saml_configuration = social_app.saml_configurations.first()

    add_user_logo(user, extra_data, saml_configuration)
    handle_role_mapping(user, extra_data, social_app, saml_configuration)
    if saml_configuration and saml_configuration.save_saml_response_logs:
        handle_saml_logs_save(user, extra_data, social_app)

    return user


def add_user_logo(user, extra_data, saml_configuration=None):
    # use the attribute name configured in the SAML Configuration, falling
    # back to "jpegPhoto" when it is left empty
    logo_key = (saml_configuration.user_logo if saml_configuration and saml_configuration.user_logo else None) or "jpegPhoto"
    try:
        if extra_data.get(logo_key) and user.logo.name in ["userlogos/user.jpg", "", None]:
            base64_string = extra_data.get(logo_key)[0]
            image_data = base64.b64decode(base64_string)
            image_content = ContentFile(image_data)
            user.logo.save('user.jpg', image_content, save=True)
    except Exception as e:
        logging.error(e)
    return True


def handle_role_mapping(user, extra_data, social_app, saml_configuration):
    if not saml_configuration:
        return False

    rbac_groups = []
    role = "member"
    # get groups key from configuration / attributes mapping
    groups_key = saml_configuration.groups
    groups = extra_data.get(groups_key, [])
    # groups is a list of group_ids here

    if groups:
        rbac_groups = RBACGroup.objects.filter(identity_provider=social_app, uid__in=groups)

    try:
        # try to get the role, always use member as fallback
        role_key = saml_configuration.role
        role = extra_data.get(role_key, "student")
        if role and isinstance(role, list):
            role = role[0]

        # populate global role
        global_role = social_app.global_roles.filter(name=role).first()
        if global_role:
            user.set_role_from_mapping(global_role.map_to)

        group_role = social_app.group_roles.filter(name=role).first()
        if group_role:
            if group_role.map_to in ['member', 'contributor', 'manager']:
                role = group_role.map_to

    except Exception as e:
        logging.error(e)

    role = role if role in ['member', 'contributor', 'manager'] else 'member'

    for rbac_group in rbac_groups:
        membership = RBACMembership.objects.filter(user=user, rbac_group=rbac_group).first()
        if membership and role != membership.role:
            membership.role = role
            membership.save(update_fields=["role"])
        if not membership:
            try:
                # use role from early above
                membership = RBACMembership.objects.create(user=user, rbac_group=rbac_group, role=role)
            except Exception as e:
                logging.error(e)
    # if remove_from_groups setting is True and user is part of groups for this
    # social app that are not included anymore on the response, then remove user from group
    if saml_configuration.remove_from_groups:
        for group in user.rbac_groups.filter(identity_provider=social_app):
            if group not in rbac_groups:
                group.members.remove(user)

    return True


def handle_saml_logs_save(user, extra_data, social_app):
    # do not save jpegPhoto, if it exists
    extra_data.pop("jpegPhoto", None)
    log = IdentityProviderUserLog.objects.create(user=user, identity_provider=social_app, logs=extra_data)  # noqa
    return True
