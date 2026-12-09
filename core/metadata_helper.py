# -*- coding: utf-8 -*-
"""Чтение метаданных (FLAC и WAV), поиск обложек, запись iTunes-атомов."""

from __future__ import annotations

import re
from pathlib import Path

import musicbrainzngs
from mutagen.flac import FLAC
from mutagen.wave import WAVE
from mutagen.mp4 import MP4, MP4Cover

from config import MUSICBRAINZ_USERAGENT

musicbrainzngs.set_useragent(*MUSICBRAINZ_USERAGENT)


_EMPTY_META = {
    "title": None, "artist": None, "album": None,
    "albumartist": None, "date": None, "genre": None,
    "tracknumber": None, "tracktotal": None,
    "discnumber": None, "disctotal": None,
    "composer": None, "compilation": None, "artwork": None,
}


class MetadataHelper:
    _album_cache: dict[tuple[str, str], dict | None] = {}

    # ==================================================================
    # Public dispatcher
    # ==================================================================
    @staticmethod
    def read_metadata(file_path: Path) -> dict:
        ext = file_path.suffix.lower()
        if ext == ".flac":
            return MetadataHelper._read_flac_metadata(file_path)
        if ext == ".wav":
            return MetadataHelper._read_wav_metadata(file_path)
        print(f"  [metadata] unsupported input format: {ext}, using filename")
        return MetadataHelper._parse_filename(file_path)

    # ==================================================================
    # FLAC
    # ==================================================================
    @staticmethod
    def _read_flac_metadata(file_path: Path) -> dict:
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

    # ==================================================================
    # WAV
    # ==================================================================
    @staticmethod
    def _read_wav_metadata(file_path: Path) -> dict:
        """WAV может содержать ID3-чанк или RIFF INFO-чанк.
        mutagen.wave.WAVE читает оба варианта. Если тегов нет —
        вытаскиваем artist/title/track из имени файла."""
        meta = dict(_EMPTY_META)

        try:
            audio = WAVE(file_path)
            tags = audio.tags or {}
        except Exception as exc:
            print(f"  [wav] parse error: {exc}")
            tags = {}

        def first(*keys):
            for k in keys:
                try:
                    v = tags.get(k)
                except Exception:
                    v = None
                if not v:
                    continue
                # ID3-фрейм возвращает объект с .text
                if hasattr(v, "text") and v.text:
                    return str(v.text[0])
                # _WaveRIFFTags / dict возвращают строку
                return str(v)
            return None

        # ID3 (TIT2/TPE1/…) сначала, потом RIFF INFO (INAM/IART/…)
        meta["title"]       = first("TIT2", "INAM")
        meta["artist"]      = first("TPE1", "IART")
        meta["album"]       = first("TALB", "IPRD")
        meta["albumartist"] = first("TPE2")
        meta["date"]        = first("TDRC", "ICRD")
        meta["genre"]       = first("TCON", "IGNR")
        meta["composer"]    = first("TCOM", "IMUS")

        track = first("TRCK", "ITRK")
        if track:
            if "/" in track:
                n, t = track.split("/", 1)
                meta["tracknumber"] = n
                meta["tracktotal"] = t
            else:
                meta["tracknumber"] = track

        disc = first("TPOS")
        if disc:
            if "/" in disc:
                n, t = disc.split("/", 1)
                meta["discnumber"] = n
                meta["disctotal"] = t
            else:
                meta["discnumber"] = disc

        # Обложка из APIC-фрейма (если кто-то её вписал)
        try:
            for k in tags.keys():
                if str(k).startswith("APIC"):
                    meta["artwork"] = tags[k].data
                    break
        except Exception:
            pass

        # Fallback: имя файла для пустых полей
        if not meta["title"] or not meta["artist"]:
            parsed = MetadataHelper._parse_filename(file_path)
            for k, v in parsed.items():
                if v and not meta.get(k):
                    meta[k] = v

        return meta

    # ==================================================================
    # Filename fallback
    # ==================================================================
    @staticmethod
    def _parse_filename(file_path: Path) -> dict:
        """Пытается извлечь номер трека, артиста и название из имени файла.

        Примеры: '01 - Artist - Title.wav', 'Artist - Title.wav',
                 '01 Title.wav', 'Title.wav'.
        """
        meta = dict(_EMPTY_META)
        stem = file_path.stem

        # Ведущий номер трека: '01 ', '01. ', '01 - ', '01_'
        m = re.match(r"^(\d{1,3})[.\s\-_]+(.+)$", stem)
        if m:
            meta["tracknumber"] = str(int(m.group(1)))
            stem = m.group(2).strip()

        # 'Artist - Title'
        if " - " in stem:
            artist, title = stem.split(" - ", 1)
            meta["artist"] = artist.strip()
            meta["title"] = title.strip()
        else:
            meta["title"] = stem

        return meta

    # ==================================================================
    # Image validation
    # ==================================================================
    @staticmethod
    def is_valid_image(data: bytes) -> str | None:
        if not data or len(data) < 12:
            return None
        if data[:3] == b"\xff\xd8\xff":
            return "jpeg"
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return "png"
        return None

    # ==================================================================
    # Cover fetching
    # ==================================================================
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

    # ==================================================================
    # MusicBrainz enrichment
    # ==================================================================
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
        # Если нет album, но есть artist+title — ищем по recording
        if not album and artist and title:
            try:
                print(f'  [metadata] recording search: artist:"{artist}" AND recording:"{title}"')
                result = musicbrainzngs.search_recordings(
                    query=f'artist:"{artist}" AND recording:"{title}"',
                    limit=3,
                )
                recs = result.get("recording-list", [])
                for rec in recs:
                    releases = rec.get("release-list", [])
                    if releases:
                        album_name = releases[0].get("title")
                        if album_name:
                            print(f"  [metadata] resolved album: {album_name!r}")
                            album = album_name
                            break
            except Exception as exc:
                print(f"  [metadata] recording lookup failed: {exc}")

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

        if rel.get("title") and not album:
            enriched["album"] = rel["title"]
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

    # ==================================================================
    # M4A writing (unchanged)
    # ==================================================================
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