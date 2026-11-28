from datetime import timedelta

from django import forms
from django.utils import timezone

from core.models import SiteSettings

from .availability import is_available
from .pricing import quote

DT_FORMATS = ["%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"]


class BookingForm(forms.Form):
    start = forms.DateTimeField(
        input_formats=DT_FORMATS,
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
    )
    end = forms.DateTimeField(
        input_formats=DT_FORMATS,
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
    )
    pickup_location = forms.CharField(max_length=255, label="Pickup location")
    destination = forms.CharField(max_length=255, label="Where will you use the car?")
    trip_note = forms.CharField(
        required=False, label="Trip note (optional)", widget=forms.Textarea(attrs={"rows": 3})
    )
    driver_food_by_customer = forms.TypedChoiceField(
        choices=[("1", "pay"), ("0", "self")],
        coerce=lambda v: v == "1",
        initial="1",
        widget=forms.RadioSelect,
        label="Driver's food",
    )

    def __init__(self, car, data=None, **kwargs):
        super().__init__(data, **kwargs)
        self.car = car
        self.site = SiteSettings.load()
        self.quote = None
        for name, field in self.fields.items():
            if name != "driver_food_by_customer":
                field.widget.attrs["class"] = (
                    "w-full rounded-md border border-slate-300 px-3 py-2 "
                    "focus:border-indigo-500 focus:outline-none"
                )
        self.fields["driver_food_by_customer"].choices = [
            ("1", f"I'll pay driver's food (৳{self.site.driver_food_per_day:,.0f}/day)"),
            ("0", "I'll arrange the driver's food myself"),
        ]

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start"), cleaned.get("end")
        if start is None or end is None:
            return cleaned
        if end <= start:
            raise forms.ValidationError("End must be after start")
        if start < timezone.now():
            raise forms.ValidationError("Start time is in the past")
        if end - start < timedelta(hours=self.site.min_hours):
            raise forms.ValidationError(f"Minimum booking is {self.site.min_hours} hours")
        if not is_available(self.car, start, end):
            raise forms.ValidationError("This car is not available for that time")
        self.quote = quote(
            self.car, start, end, cleaned.get("driver_food_by_customer") is not False, self.site
        )
        return cleaned


class QuoteForm(BookingForm):
    """Same date/availability rules, but trip details are not needed to price."""

    def __init__(self, car, data=None, **kwargs):
        super().__init__(car, data, **kwargs)
        for name in ("pickup_location", "destination"):
            self.fields[name].required = False
        self.fields["driver_food_by_customer"].required = False
