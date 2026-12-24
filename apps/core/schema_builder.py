from pydantic import BaseModel, Field, create_model


class Step1Schema(BaseModel):
    best: str = Field(description="Text or summary of the selected source")
    sources: list[str] = Field(description="RawItem IDs that contributed to the chosen post")
    external_sources: list[str] = Field(
        default_factory=list,
        description="All relevant verification URLs for the winning item. Do not rank or drop usable URLs.",
    )
    tags: list[str] = Field(
        default_factory=list,
        description="Additional topic tags for the winning item. Do not repeat profile note tags.",
    )


class ForwardActionSchema(BaseModel):
    eligible: bool = False
    platform_origin: str = Field(default="other", description="telegram, x, or other")
    ref: str | None = None


class MediaActionSchema(BaseModel):
    eligible: bool = False
    url: str | None = None


class Step2ActionsSchema(BaseModel):
    forward_or_repost: ForwardActionSchema = Field(default_factory=ForwardActionSchema)
    image: MediaActionSchema = Field(default_factory=MediaActionSchema)
    video: MediaActionSchema = Field(default_factory=MediaActionSchema)
    link: MediaActionSchema = Field(default_factory=MediaActionSchema)


class Step2Schema(BaseModel):
    post: str = Field(description="Drafted post text with reaction and tone cues")
    source: list[str] = Field(description="RawItem IDs used for this post")
    tags: list[str] = Field(
        default_factory=list,
        description="Hashtags that must appear on the post, including profile note tags and Step 1 tags.",
    )
    actions: Step2ActionsSchema = Field(default_factory=Step2ActionsSchema)


class FinalActionSchema(BaseModel):
    type: str = Field(description="forward_or_repost, video, image, link, or none")
    value: str | None = None


class Step3Schema(BaseModel):
    completed_text: str = Field(description="Final platform-ready post")
    source: list[str] = Field(description="RawItem IDs used for this post")
    tags: list[str] = Field(
        default_factory=list,
        description="Hashtags that must remain on the final post.",
    )
    final_action: FinalActionSchema


# Kept for older tests that still build a profile schema.
class SelectBestItemSchema(Step1Schema):
    pass


class AssetDecisionSchema(BaseModel):
    needs_asset: bool
    asset_kind: str = Field(description="none, link, image, or video")
    search_query: str = Field(default="", max_length=300)
    reason: str = Field(default="", max_length=500)


def build_draft_schema(profiles: list[str] | None = None):
    """One required string field per active format profile.

    ``max_length`` is the tightest character limit among active accounts
    that use that profile. Pass ``profiles`` to build a one-profile schema
    for regeneration.
    """
    from apps.publishing.models import PublisherAccount

    accounts = PublisherAccount.objects.filter(is_active=True)
    if profiles is not None:
        accounts = accounts.filter(format_profile__in=profiles)

    limits: dict[str, int] = {}
    for account in accounts:
        profile = account.format_profile
        if not profile.isidentifier():
            raise ValueError(f"format_profile {profile!r} is not a valid schema field")
        if profile not in limits:
            limits[profile] = account.char_limit
        else:
            limits[profile] = min(limits[profile], account.char_limit)

    if profiles is not None:
        missing = [profile for profile in profiles if profile not in limits]
        if missing:
            raise ValueError("No active account for format profile: " + ", ".join(missing))
    if not limits:
        raise ValueError("No active publisher accounts to build a draft schema")

    fields = {}
    for profile, limit in limits.items():
        max_length = limit if limit and limit > 0 else 100_000
        fields[profile] = (str, Field(max_length=max_length))
    return create_model("DraftSchema", **fields)


def build_account_schema(account):
    """One string field for this account's format, limited by this account."""
    profile = account.format_profile
    if not profile.isidentifier():
        raise ValueError(f"format_profile {profile!r} is not a valid schema field")
    limit = account.char_limit if account.char_limit and account.char_limit > 0 else 100_000
    return create_model("DraftSchema", **{profile: (str, Field(max_length=limit))})


def account_post_field(account) -> str:
    return f"post_{account.id}"


def build_accounts_schema(accounts):
    """One string field per account so Telegram and X can share one request."""
    fields = {}
    for account in accounts:
        limit = account.char_limit if account.char_limit and account.char_limit > 0 else 100_000
        fields[account_post_field(account)] = (str, Field(max_length=limit))
    if not fields:
        raise ValueError("No active publisher accounts to build a draft schema")
    return create_model("AccountDraftSchema", **fields)
