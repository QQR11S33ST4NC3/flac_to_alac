новый формат в будущем
Допустим, нужен MP3:

Создать core/converters/mp3_converter.py:

python
from core.base_converter import BaseConverter, register_converter

@register_converter
class Mp3Converter(BaseConverter):
    display_name = "MP3"
    extension = ".mp3"
    def codec_args(self):
        return ["-c:a", "libmp3lame", "-q:a", "2"]
Добавить в core/converters/__init__.py:

python
from . import mp3_converter  # noqa: F401
Всё — новый пункт появится в выпадающем списке UI автоматически. ConversionService, MetadataHelper и окно трогать не нужно.