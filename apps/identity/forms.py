from django import forms
from django.contrib.auth.forms import AuthenticationForm


class SAILoginForm(AuthenticationForm):
    username = forms.CharField(
        widget=forms.TextInput(
            attrs={"class": "input", "autofocus": True, "autocomplete": "username"}
        )
    )
    password = forms.CharField(
        widget=forms.PasswordInput(
            attrs={"class": "input", "autocomplete": "current-password"}
        )
    )
