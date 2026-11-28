from django import forms

from cars.models import BlockedPeriod, Car
from core.models import SiteSettings

INPUT = "w-full rounded-md border border-slate-300 px-3 py-2 text-base focus:border-indigo-500 focus:outline-none"
CHECK = "h-5 w-5 rounded border-slate-300 text-indigo-600"


def style_fields(form):
    for f in form.fields.values():
        w = f.widget
        if isinstance(w, forms.CheckboxInput):
            w.attrs["class"] = CHECK
        elif isinstance(w, forms.ClearableFileInput):
            w.attrs["class"] = "block w-full text-sm"
        else:
            w.attrs["class"] = INPUT


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            return []
        files = data if isinstance(data, (list, tuple)) else [data]
        return [super(MultipleImageField, self).clean(f, initial) for f in files]


class CarForm(forms.ModelForm):
    extra_images = MultipleImageField(
        required=False, label="Add more photos",
        widget=MultipleFileInput(attrs={"multiple": True, "accept": "image/*"}),
    )

    class Meta:
        model = Car
        fields = [
            "name", "brand", "model_year", "seats", "has_ac", "fuel_type", "transmission",
            "description", "hourly_rate", "daily_rate", "main_image", "is_active",
        ]
        labels = {
            "has_ac": "Air conditioning",
            "main_image": "Main photo",
            "hourly_rate": "Hourly rate (৳)",
            "daily_rate": "Daily rate (৳)",
            "is_active": "Show this car on the website",
        }
        help_texts = {"is_active": "Untick to hide the car from customers."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_fields(self)
        self.fields["description"].widget.attrs["rows"] = 4
        for name in ("hourly_rate", "daily_rate"):
            self.fields[name].widget.attrs["min"] = "1"

    def _positive(self, name):
        value = self.cleaned_data[name]
        if value is not None and value <= 0:
            raise forms.ValidationError("Must be greater than zero.")
        return value

    def clean_hourly_rate(self):
        return self._positive("hourly_rate")

    def clean_daily_rate(self):
        return self._positive("daily_rate")


class BlockedPeriodForm(forms.ModelForm):
    class Meta:
        model = BlockedPeriod
        fields = ["car", "start", "end", "reason"]
        widgets = {
            "start": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "end": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        }
        labels = {"start": "From", "end": "Until"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_fields(self)
        self.fields["car"].empty_label = "All cars"
        self.fields["car"].help_text = ""
        for name in ("start", "end"):
            self.fields[name].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"]

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start"), cleaned.get("end")
        if start and end and end <= start:
            self.add_error("end", "End must be after start.")
        return cleaned


class SiteSettingsForm(forms.ModelForm):
    class Meta:
        model = SiteSettings
        fields = [
            "business_name", "phone", "whatsapp", "email", "address", "about",
            "advance_percent", "driver_food_per_day", "min_hours", "buffer_hours", "hold_minutes",
            "ssl_store_id", "ssl_store_password", "ssl_sandbox",
        ]
        labels = {
            "advance_percent": "Advance payment (%)",
            "driver_food_per_day": "Driver food per day (৳)",
            "min_hours": "Minimum rental (hours)",
            "buffer_hours": "Gap between bookings (hours)",
            "hold_minutes": "Payment hold time (minutes)",
            "ssl_store_id": "SSLCommerz store ID",
            "ssl_store_password": "SSLCommerz store password",
            "ssl_sandbox": "Sandbox / test mode",
        }
        widgets = {
            "ssl_store_password": forms.PasswordInput(render_value=False),
            "address": forms.Textarea(attrs={"rows": 2}),
            "about": forms.Textarea(attrs={"rows": 4}),
        }
        help_texts = {
            "ssl_store_password": "Leave blank to keep the current password.",
            "ssl_sandbox": "Tick for test payments only. Untick to take real money.",
            "hold_minutes": "How long a car is held while the customer pays.",
        }

    SECTIONS = [
        ("Business info", ["business_name", "phone", "whatsapp", "email", "address", "about"]),
        ("Pricing & booking rules", ["advance_percent", "driver_food_per_day", "min_hours", "buffer_hours", "hold_minutes"]),
        ("Payment gateway", ["ssl_store_id", "ssl_store_password", "ssl_sandbox"]),
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_fields(self)
        self.fields["ssl_store_password"].required = False
        self.fields["ssl_store_password"].widget.attrs["autocomplete"] = "new-password"

    def sections(self):
        return [(title, [self[n] for n in names]) for title, names in self.SECTIONS]

    def clean_advance_percent(self):
        v = self.cleaned_data["advance_percent"]
        if v is None or not 1 <= v <= 100:
            raise forms.ValidationError("Enter a number from 1 to 100.")
        return v

    def clean_min_hours(self):
        v = self.cleaned_data["min_hours"]
        if v is None or v < 1:
            raise forms.ValidationError("Must be at least 1 hour.")
        return v

    def clean_hold_minutes(self):
        v = self.cleaned_data["hold_minutes"]
        if v is None or v < 5:
            raise forms.ValidationError("Must be at least 5 minutes.")
        return v

    def clean_ssl_store_password(self):
        pw = self.cleaned_data.get("ssl_store_password")
        return pw if pw else self.instance.ssl_store_password
