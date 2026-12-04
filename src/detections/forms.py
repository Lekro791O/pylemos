"""Серверная проверка фото и ручного состава перекуса."""

from decimal import Decimal
from uuid import uuid4

from django import forms
from django.contrib.auth.models import AbstractBaseUser
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from PIL import Image, UnidentifiedImageError

from .fruits import FRUITS
from .models import DiaryEntry

MAX_PHOTO_BYTES = 10 * 1024 * 1024
MAX_PHOTO_PIXELS = 25_000_000
PHOTO_EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png"}


class PhotoForm(forms.Form):
    photo = forms.FileField(
        allow_empty_file=True,
        error_messages={"required": "Выберите фотографию."},
    )

    def clean_photo(self) -> UploadedFile:
        photo: UploadedFile = self.cleaned_data["photo"]
        if not photo.size:
            raise ValidationError("Файл пуст. Выберите другую фотографию.")
        if photo.size > MAX_PHOTO_BYTES:
            raise ValidationError("Фото должно быть не больше 10 МБ.")
        try:
            with Image.open(photo, formats=list(PHOTO_EXTENSIONS)) as image:
                if image.width * image.height > MAX_PHOTO_PIXELS:
                    raise ValidationError("Фото должно быть не больше 25 Мп.")
                image.verify()
                self.photo_extension = PHOTO_EXTENSIONS[image.format or ""]
            photo.seek(0)
            with Image.open(photo, formats=list(PHOTO_EXTENSIONS)) as image:
                image.load()
        except UnidentifiedImageError as error:
            raise ValidationError(
                "Выберите исправный файл JPEG или PNG."
            ) from error
        except Image.DecompressionBombError as error:
            raise ValidationError(
                "Фото должно быть не больше 25 Мп."
            ) from error
        except (OSError, SyntaxError, ValueError) as error:
            raise ValidationError(
                "Фото повреждено. Выберите другой файл JPEG или PNG."
            ) from error
        finally:
            photo.seek(0)
        return photo


class SnackForm(PhotoForm):
    fruits = forms.MultipleChoiceField(
        choices=FRUITS.items(),
        widget=forms.CheckboxSelectMultiple,
        label="Фрукты",
        error_messages={
            "required": "Выберите хотя бы один фрукт.",
            "invalid_choice": "Выберите фрукты из списка.",
        },
    )
    mass_grams = forms.DecimalField(
        label="Общая масса, г (необязательно)",
        required=False,
        min_value=Decimal("0.1"),
        max_digits=7,
        decimal_places=1,
        widget=forms.NumberInput(attrs={"inputmode": "decimal"}),
    )

    def save(self, owner: AbstractBaseUser) -> DiaryEntry:
        """Сохранить проверенные данные и убрать фото при сбое записи."""
        selected = self.cleaned_data["fruits"]
        fruits = [fruit for fruit in FRUITS if fruit in selected]
        snack = DiaryEntry(
            owner=owner,
            title=", ".join(FRUITS[fruit] for fruit in fruits),
            fruits=fruits,
            mass_grams=self.cleaned_data["mass_grams"],
        )
        snack.photo.save(
            f"{uuid4().hex}{self.photo_extension}",
            self.cleaned_data["photo"],
            save=False,
        )
        try:
            snack.save()
        except Exception:
            snack.photo.delete(save=False)
            raise
        return snack
