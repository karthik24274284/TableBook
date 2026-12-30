"""Small helpers shared by all apps."""
from django import forms


class StyledCheckboxSelectMultiple(forms.CheckboxSelectMultiple):
    """Checkbox list where each checkbox (not the wrapper) gets Bootstrap's class."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        option["attrs"]["class"] = "form-check-input"
        return option


class StyledRadioSelect(forms.RadioSelect):
    """Radio list where each radio (not the wrapper) gets Bootstrap's class."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        option["attrs"]["class"] = "form-check-input"
        return option


def style_form(form):
    """Add Bootstrap 5 classes to every widget in a form."""
    for field in form.fields.values():
        widget = field.widget
        if isinstance(widget, forms.CheckboxInput):
            css = "form-check-input"
        elif isinstance(widget, (forms.CheckboxSelectMultiple, forms.RadioSelect)):
            continue  # The custom widgets put the class on each option input.
        elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
            css = "form-select"
        else:
            css = "form-control"
        existing = widget.attrs.get("class", "")
        widget.attrs["class"] = f"{existing} {css}".strip()
    return form


def checkbox_inputs(form, *field_names):
    for name in field_names:
        field = form.fields.get(name)
        if field is not None and isinstance(field.widget, forms.CheckboxInput):
            existing = field.widget.attrs.get("class", "")
            field.widget.attrs["class"] = f"{existing} form-check-input".strip()
    return form


def style_formset(formset):
    for form in formset.forms:
        # Do not touch management form hidden inputs.
        if form.prefix == "" and not form.fields:
            continue
        style_form(form)
    return formset
