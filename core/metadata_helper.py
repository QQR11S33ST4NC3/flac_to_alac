# -*- coding: utf-8 -*-
"""Чтение FLAC-тегов, поиск обложек и обогащение из MusicBrainz,
запись iTunes-атомов в M4A через mutagen."""

from __future__ import annotations

from pathlib import Path

import musicbrainzngs
from mutagen.flac import FLAC
from mutagen.mp4 import MP4, MP4Cover

from config import MUSICBRAINZ_USERAGENT

musicbrainzngs.set_useragent(*MUSICBRAINZ_USERAGENT)


class MetadataHelper:
    # Кэш по (artist, album) — один запрос на альбом, не на трек.
    _album_cache: dict[tuple[str, str], dict | None] = {}

    # ---------------- FLAC reading ----------------
    @staticmethod
    def read_flac_metadata(file_path: Path) -> dict:
        audio = FLAC(file_path)
        tags = audio.tags or {}

        def first(*keys):
            for k in keys:
                vals = tags.get(k)
                if vals:
                    return vals[0]
            return None

        artwork = audio.pictures[0].data if audio.pictures else None

        return {
            "title":       first("title"),
            "artist":      first("artist"),
            "album":       first("album"),
            "albumartist": first("albumartist", "album artist", "album_artist"),
            "date":        first("date", "year"),
            "genre":       first("genre"),
            "tracknumber": first("tracknumber", "track"),
            "tracktotal":  first("tracktotal", "totaltracks"),
            "discnumber":  first("discnumber", "disc"),
            "disctotal":   first("disctotal", "totaldiscs"),
            "composer":    first("composer"),
            "compilation": first("compilation"),
            "artwork":     artwork,
        }

    # ---------------- Image validation ----------------
    @staticmethod
    def is_valid_image(data: bytes) -> str | None:
        if not data or len(data) < 12:
            return None
        if data[:3] == b"\xff\xd8\xff":
            return "jpeg"
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return "png"
        return None

    # ---------------- Cover fetching ----------------
    @staticmethod
    def fetch_cover_art(title, artist, album) -> bytes | None:
        strategies = []
        if artist and album:
            strategies.append(f'artist:"{artist}" AND release:"{album}"')
        if album:
            strategies.append(f'release:"{album}"')
        if artist and title:
            strategies.append(f'artist:"{artist}" AND recording:"{title}"')
        if title:
            strategies.append(f'recording:"{title}"')

        if not strategies:
            print("  [cover] no usable metadata")
            return None

        for query in strategies:
            try:
                print(f"  [cover] search: {query}")
                result = musicbrainzngs.search_releases(query=query, limit=5)
                for release in result.get("release-list", []):
                    rid = release["id"]
                    try:
                        data = musicbrainzngs.get_image_front(rid)
                    except Exception as exc:
                        print(f"  [cover] release {rid}: {exc}")
                        continue
                    fmt = MetadataHelper.is_valid_image(data)
                    if fmt:
                        print(f"  [cover] found ({fmt}, {len(data)} bytes)")
                        return data
                    print(f"  [cover] release {rid}: not a valid image")
            except Exception as exc:
                print(f"  [cover] query failed: {exc}")

        print("  [cover] no cover found")
        return None

    # ---------------- MusicBrainz enrichment ----------------
    @staticmethod
    def _get_album_info(artist: str, album: str) -> dict | None:
        key = (
            (artist or "").lower().strip(),
            (album or "").lower().strip(),
        )
        if key in MetadataHelper._album_cache:
            return MetadataHelper._album_cache[key]

        if not (artist and album):
            MetadataHelper._album_cache[key] = None
            return None

        try:
            query = f'artist:"{artist}" AND release:"{album}"'
            print(f"  [metadata] search: {query}")
            result = musicbrainzngs.search_releases(query=query, limit=3)
            releases = result.get("release-list", [])
            if not releases:
                MetadataHelper._album_cache[key] = None
                return None

            release_id = releases[0]["id"]
            detail = musicbrainzngs.get_release_by_id(
                release_id,
                includes=[
                    "artist-credits", "recordings", "genres", "tags",
                    "release-groups",
                ],
            )
            rel = detail.get("release", {})
            MetadataHelper._album_cache[key] = rel
            print(f"  [metadata] found release {release_id}")
            return rel
        except Exception as exc:
            print(f"  [metadata] album lookup failed: {exc}")
            MetadataHelper._album_cache[key] = None
            return None

    @staticmethod
    def fetch_metadata_from_internet(title, artist, album) -> dict:
        rel = MetadataHelper._get_album_info(artist, album)
        if not rel:
            return {}

        enriched: dict[str, str] = {}

        artist_credit = rel.get("artist-credit", [])
        if artist_credit:
            albumartist = "".join(
                (a.get("name", "") or "") + (a.get("joinphrase", "") or "")
                for a in artist_credit
            ).strip()
            if albumartist:
                enriched["albumartist"] = albumartist

        if rel.get("date"):
            enriched["date"] = rel["date"]

        tags = rel.get("tag-list", [])
        if tags:
            tags_sorted = sorted(
                tags, key=lambda t: int(t.get("count", 0)), reverse=True
            )
            enriched["genre"] = tags_sorted[0].get("name", "").title()

        medium_list = rel.get("medium-list", [])
        if medium_list:
            enriched["disctotal"] = str(len(medium_list))
            total_tracks = sum(len(m.get("track-list", [])) for m in medium_list)
            if total_tracks:
                enriched["tracktotal"] = str(total_tracks)

            title_lower = (title or "").lower().strip()
            if title_lower:
                for medium_idx, medium in enumerate(medium_list, 1):
                    for track in medium.get("track-list", []):
                        rec_title = (
                            track.get("recording", {}).get("title", "") or ""
                        ).lower().strip()
                        if rec_title == title_lower:
                            enriched["tracknumber"] = track.get("number", "")
                            enriched["discnumber"] = str(medium_idx)
                            break

        return enriched

    # ---------------- M4A writing ----------------
    @staticmethod
    def write_m4a_tags(
        m4a_path: Path,
        meta: dict,
        cover_bytes: bytes | None,
        cover_format: str | None,
    ) -> None:
        audio = MP4(m4a_path)

        if meta.get("title"):
            audio["\xa9nam"] = [str(meta["title"])]
        if meta.get("artist"):
            audio["\xa9ART"] = [str(meta["artist"])]
        if meta.get("album"):
            audio["\xa9alb"] = [str(meta["album"])]
        if meta.get("date"):
            audio["\xa9day"] = [str(meta["date"])]
        if meta.get("genre"):
            audio["\xa9gen"] = [str(meta["genre"])]
        if meta.get("composer"):
            audio["\xa9wrt"] = [str(meta["composer"])]

        album_artist = meta.get("albumartist") or meta.get("artist")
        if album_artist:
            audio["aART"] = [str(album_artist)]

        trkn = MetadataHelper._parse_pair(
            meta.get("tracknumber"), meta.get("tracktotal")
        )
        if trkn:
            audio["trkn"] = [trkn]

        disk = MetadataHelper._parse_pair(
            meta.get("discnumber"), meta.get("disctotal")
        )
        if disk:
            audio["disk"] = [disk]

        comp = (meta.get("compilation") or "").lower()
        if comp in ("1", "true", "yes"):
            audio["cpil"] = True

        if cover_bytes and cover_format:
            fmt = (
                MP4Cover.FORMAT_PNG if cover_format == "png"
                else MP4Cover.FORMAT_JPEG
            )
            audio["covr"] = [MP4Cover(cover_bytes, imageformat=fmt)]

        audio.save()

    @staticmethod
    def _parse_pair(number, total) -> tuple[int, int] | None:
        if not number:
            return None
        try:
            s = str(number)
            if "/" in s:
                n, t = s.split("/", 1)
                return (int(n), int(t))
            n = int(s)
            t = int(total) if total else 0
            return (n, t)
        except (ValueError, TypeError):
            return None