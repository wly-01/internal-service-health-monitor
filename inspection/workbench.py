from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.views import LoginView
from django.shortcuts import render


class WorkbenchLoginView(LoginView):
    template_name = "inspection/login.html"
    next_page = "workbench"


@staff_member_required(login_url="workbench-login")
def workbench(request):
    return render(request, "inspection/workbench.html")
