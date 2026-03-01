import base64
import hashlib
import os
import secrets
import time
import urllib.parse
from datetime import timedelta

import requests
from django.shortcuts import redirect
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from core.services import get_current_local_user
from sns_integration.models import (
    SnsChannel,
    UserSnsAccount,
    YoutubeOAuthState,
    YoutubeOAuthToken,
    YoutubeProfileSnapshot,
)
from sns_integration.serializers import (
    SnsChannelSerializer,
    UserSnsAccountSerializer,
    YoutubeProfileSyncSerializer,
)


class SnsChannelsView(APIView):
    def get(self, request):
        qs = SnsChannel.objects.filter(is_active=True).order_by("id")
        return Response(SnsChannelSerializer(qs, many=True).data)


class MeSnsAccountsView(APIView):
    def get(self, request):
        user = get_current_local_user(request)
        qs = UserSnsAccount.objects.filter(user=user).select_related("sns_channel").order_by("id")
        return Response(UserSnsAccountSerializer(qs, many=True).data)


class SnsImportView(APIView):
    def post(self, request):
        # PoC placeholder: return an auth url.
        code = request.data.get("snsChannelCode")
        if not code:
            return Response({"detail": "snsChannelCode is required"}, status=400)
        return Response({"authUrl": f"https://example.com/oauth/{code}"})


class YoutubeProfileSyncView(APIView):
    def post(self, request):
        user = get_current_local_user(request)
        serializer = YoutubeProfileSyncSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        obj = YoutubeProfileSnapshot.objects.create(
            user=user,
            provider=str(data.get("provider") or "youtube"),
            synced_at=data["synced_at"],
            profile=data.get("profile") or {},
        )

        return Response({"ok": True, "id": obj.id})


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("utf-8").rstrip("=")


def _make_pkce_pair() -> tuple[str, str]:
    # RFC 7636: code_verifier 43..128 chars. Use urlsafe token and strip '='.
    verifier = secrets.token_urlsafe(96).rstrip("=")
    digest = hashlib.sha256(verifier.encode("utf-8")).digest()
    challenge = _b64url(digest)
    return verifier, challenge


def _get_google_oauth_cfg() -> dict[str, str]:
    client_id = os.getenv("GOOGLE_OAUTH_CLIENT_ID", "").strip()
    client_secret = os.getenv("GOOGLE_OAUTH_CLIENT_SECRET", "").strip()
    redirect_uri = os.getenv("YOUTUBE_OAUTH_REDIRECT_URI", "").strip()
    frontend_base = os.getenv("FRONTEND_BASE_URL", "").strip()
    if not client_id:
        raise RuntimeError("GOOGLE_OAUTH_CLIENT_ID is required")
    if not redirect_uri:
        raise RuntimeError("YOUTUBE_OAUTH_REDIRECT_URI is required")
    if not frontend_base:
        raise RuntimeError("FRONTEND_BASE_URL is required")
    return {
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "frontend_base": frontend_base,
    }


class YoutubeOAuthStatusView(APIView):
    def get(self, request):
        user = get_current_local_user(request)
        token = YoutubeOAuthToken.objects.filter(user=user).first()
        return Response({"connected": bool(token)})


class YoutubeOAuthStartView(APIView):
    def get(self, request):
        user = get_current_local_user(request)
        cfg = _get_google_oauth_cfg()

        verifier, challenge = _make_pkce_pair()
        state = secrets.token_urlsafe(32).rstrip("=")

        YoutubeOAuthState.objects.create(user=user, state=state, code_verifier=verifier)

        # YouTube readonly
        scope = "https://www.googleapis.com/auth/youtube.readonly"
        params = {
            "client_id": cfg["client_id"],
            "redirect_uri": cfg["redirect_uri"],
            "response_type": "code",
            "scope": scope,
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)
        return Response({"authUrl": url})


class YoutubeOAuthCallbackView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        cfg = _get_google_oauth_cfg()

        code = (request.query_params.get("code") or "").strip()
        state = (request.query_params.get("state") or "").strip()
        err = (request.query_params.get("error") or "").strip()

        if err:
            return redirect(f"{cfg['frontend_base']}/analysis/youtube?oauth=error&reason={urllib.parse.quote(err)}")
        if not code or not state:
            return redirect(f"{cfg['frontend_base']}/analysis/youtube?oauth=error&reason=missing_code_or_state")

        st = YoutubeOAuthState.objects.select_related("user").filter(state=state).first()
        if st is None:
            return redirect(f"{cfg['frontend_base']}/analysis/youtube?oauth=error&reason=invalid_state")

        token_url = "https://oauth2.googleapis.com/token"
        data = {
            "client_id": cfg["client_id"],
            "redirect_uri": cfg["redirect_uri"],
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": st.code_verifier,
        }
        # For web clients, include secret when available.
        if cfg["client_secret"]:
            data["client_secret"] = cfg["client_secret"]

        resp = requests.post(token_url, data=data, timeout=20)
        if resp.status_code < 200 or resp.status_code >= 300:
            reason = urllib.parse.quote(resp.text[:200])
            return redirect(f"{cfg['frontend_base']}/analysis/youtube?oauth=error&reason=token_exchange_failed:{reason}")

        payload = resp.json()
        access_token = payload.get("access_token") or ""
        refresh_token = payload.get("refresh_token")
        scope = payload.get("scope")
        token_type = payload.get("token_type")
        expires_in = payload.get("expires_in")

        expires_at = None
        try:
            if expires_in is not None:
                expires_at = timezone.now() + timedelta(seconds=int(expires_in))
        except Exception:
            expires_at = None

        if not access_token:
            return redirect(f"{cfg['frontend_base']}/analysis/youtube?oauth=error&reason=missing_access_token")

        YoutubeOAuthToken.objects.update_or_create(
            user=st.user,
            defaults={
                "access_token": access_token,
                "refresh_token": refresh_token,
                "scope": scope,
                "token_type": token_type,
                "expires_at": expires_at,
            },
        )
        st.delete()
        return redirect(f"{cfg['frontend_base']}/analysis/youtube?oauth=connected")


def _refresh_youtube_token_if_needed(*, token: YoutubeOAuthToken, cfg: dict[str, str]) -> YoutubeOAuthToken:
    if token.expires_at is None:
        return token
    if token.expires_at > timezone.now() + timedelta(seconds=60):
        return token
    if not token.refresh_token:
        return token

    token_url = "https://oauth2.googleapis.com/token"
    data = {
        "client_id": cfg["client_id"],
        "grant_type": "refresh_token",
        "refresh_token": token.refresh_token,
    }
    if cfg["client_secret"]:
        data["client_secret"] = cfg["client_secret"]

    resp = requests.post(token_url, data=data, timeout=20)
    if resp.status_code < 200 or resp.status_code >= 300:
        return token

    payload = resp.json()
    access_token = payload.get("access_token")
    expires_in = payload.get("expires_in")
    scope = payload.get("scope")
    token_type = payload.get("token_type")

    if access_token:
        token.access_token = access_token
    if scope:
        token.scope = scope
    if token_type:
        token.token_type = token_type
    try:
        if expires_in is not None:
            token.expires_at = timezone.now() + timedelta(seconds=int(expires_in))
    except Exception:
        pass

    token.save(update_fields=["access_token", "scope", "token_type", "expires_at", "updated_at"])
    return token


def _yt_get(*, access_token: str, path: str, params: dict[str, object]) -> dict:
    url = "https://www.googleapis.com/youtube/v3" + path
    headers = {"Authorization": f"Bearer {access_token}"}
    r = requests.get(url, headers=headers, params=params, timeout=30)
    if r.status_code < 200 or r.status_code >= 300:
        raise RuntimeError(f"youtube api failed: path={path} status={r.status_code} body={r.text[:200]}")
    return r.json()


class YoutubeImportView(APIView):
    def post(self, request):
        user = get_current_local_user(request)
        cfg = _get_google_oauth_cfg()
        token = YoutubeOAuthToken.objects.filter(user=user).first()
        if token is None:
            return Response({"detail": "YouTube is not connected"}, status=400)

        token = _refresh_youtube_token_if_needed(token=token, cfg=cfg)
        access_token = token.access_token

        subs_data = _yt_get(
            access_token=access_token,
            path="/subscriptions",
            params={"part": "snippet,contentDetails", "mine": True, "maxResults": 50},
        )
        playlists_data = _yt_get(
            access_token=access_token,
            path="/playlists",
            params={"part": "snippet,contentDetails", "mine": True, "maxResults": 50},
        )

        subs_items = subs_data.get("items") or []
        playlist_items = playlists_data.get("items") or []

        subscriptions = [
            {
                "subscription_id": (it.get("id") or ""),
                "channel_id": (((it.get("snippet") or {}).get("resourceId") or {}).get("channelId") or ""),
                "title": ((it.get("snippet") or {}).get("title") or ""),
                "description": ((it.get("snippet") or {}).get("description") or ""),
                "subscribed_at": ((it.get("snippet") or {}).get("publishedAt") or ""),
                "total_item_count": int(((it.get("contentDetails") or {}).get("totalItemCount") or 0)),
                "new_item_count": int(((it.get("contentDetails") or {}).get("newItemCount") or 0)),
            }
            for it in subs_items
        ]

        playlists = [
            {
                "playlist_id": (it.get("id") or ""),
                "title": ((it.get("snippet") or {}).get("title") or ""),
                "description": ((it.get("snippet") or {}).get("description") or ""),
                "created_at": ((it.get("snippet") or {}).get("publishedAt") or ""),
                "item_count": int(((it.get("contentDetails") or {}).get("itemCount") or 0)),
            }
            for it in playlist_items
        ]

        channel_ids = [s["channel_id"] for s in subscriptions if s.get("channel_id")]
        channels: list[dict[str, object]] = []
        if channel_ids:
            # YouTube channels API supports 50 ids per request
            for i in range(0, len(channel_ids), 50):
                ids = channel_ids[i : i + 50]
                ch_data = _yt_get(
                    access_token=access_token,
                    path="/channels",
                    params={"part": "snippet,statistics,topicDetails", "id": ",".join(ids), "maxResults": 50},
                )
                for it in ch_data.get("items") or []:
                    snippet = it.get("snippet") or {}
                    stats = it.get("statistics") or {}
                    topic = it.get("topicDetails") or {}
                    channels.append(
                        {
                            "channel_id": (it.get("id") or ""),
                            "title": (snippet.get("title") or ""),
                            "description": (snippet.get("description") or ""),
                            "country": (snippet.get("country") or ""),
                            "subscriber_count": int((stats.get("subscriberCount") or 0)),
                            "view_count": int((stats.get("viewCount") or 0)),
                            "video_count": int((stats.get("videoCount") or 0)),
                            "topic_categories": topic.get("topicCategories") or [],
                        }
                    )

        # Pick first playlist and fetch items/videos (best-effort)
        playlist_items_out: list[dict[str, object]] = []
        videos_out: list[dict[str, object]] = []

        selected_playlist_id = playlists[0]["playlist_id"] if playlists else ""
        if selected_playlist_id:
            pli_data = _yt_get(
                access_token=access_token,
                path="/playlistItems",
                params={"part": "snippet,contentDetails", "playlistId": selected_playlist_id, "maxResults": 50},
            )
            for it in pli_data.get("items") or []:
                snippet = it.get("snippet") or {}
                cd = it.get("contentDetails") or {}
                playlist_items_out.append(
                    {
                        "playlist_item_id": (it.get("id") or ""),
                        "playlist_id": (snippet.get("playlistId") or ""),
                        "position": int((snippet.get("position") or 0)),
                        "added_at": (snippet.get("publishedAt") or ""),
                        "video_id": (cd.get("videoId") or ""),
                    }
                )

            video_ids = [it["video_id"] for it in playlist_items_out if it.get("video_id")]
            if video_ids:
                for i in range(0, len(video_ids), 50):
                    ids = video_ids[i : i + 50]
                    v_data = _yt_get(
                        access_token=access_token,
                        path="/videos",
                        params={"part": "snippet,contentDetails,statistics", "id": ",".join(ids), "maxResults": 50},
                    )
                    for it in v_data.get("items") or []:
                        snippet = it.get("snippet") or {}
                        stats = it.get("statistics") or {}
                        cd = it.get("contentDetails") or {}
                        videos_out.append(
                            {
                                "video_id": (it.get("id") or ""),
                                "title": (snippet.get("title") or ""),
                                "description": (snippet.get("description") or ""),
                                "tags": snippet.get("tags") or [],
                                "duration": (cd.get("duration") or ""),
                                "view_count": int((stats.get("viewCount") or 0)),
                                "like_count": int((stats.get("likeCount") or 0)),
                                "comment_count": int((stats.get("commentCount") or 0)),
                            }
                        )

        channel_names = [c.get("title") for c in channels if c.get("title")]
        keyword_set: set[str] = set()
        for v in videos_out:
            for tag in (v.get("tags") or []):
                if isinstance(tag, str) and tag:
                    keyword_set.add(tag)

        profile = {
            "subscriptions": subscriptions,
            "channels": channels,
            "playlists": playlists,
            "playlist_items": playlist_items_out,
            "videos": videos_out,
        }

        obj = YoutubeProfileSnapshot.objects.create(
            user=user,
            provider="youtube",
            synced_at=timezone.now(),
            profile=profile,
        )

        return Response(
            {
                "ok": True,
                "snapshotId": obj.id,
                "taste": {
                    "channels": channel_names,
                    "keywords": sorted(keyword_set),
                },
            }
        )
