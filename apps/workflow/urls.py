from django.urls import path

from . import views

app_name = "workflow"

urlpatterns = [
    path("", views.task_list, name="tasks"),
]
