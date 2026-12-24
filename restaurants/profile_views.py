from django.contrib import messages
from django.shortcuts import redirect, render

from .decorators import restaurant_owner_required
from .profile_forms import ProfileForm


@restaurant_owner_required
def profile(request):
    # the form edits request.restaurant only, never an id sent by the browser
    form = ProfileForm(request.POST or None, request.FILES or None, instance=request.restaurant)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Restaurant details saved.")
        return redirect("restaurants:dashboard")
    return render(request, "restaurants/profile.html", {"form": form, "restaurant": request.restaurant})
