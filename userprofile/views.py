from django.shortcuts import render, redirect
from django.http import HttpResponse
from budgetapp.jsonresponse import JsonResponse
import json
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from datetime import datetime, timedelta
from dateutil.relativedelta import relativedelta
from .models import UserProfile
from family.models import familyMemebers

material_status_list = ['Single', 'Married']
gender_list = ['Male', 'Female']

countries = [
    "Afghanistan",
    "Albania",
    "Algeria",
    "Andorra",
    "Angola",
    "Antigua and Barbuda",
    "Argentina",
    "Armenia",
    "Australia",
    "Austria",
    "Azerbaijan",
    "Bahamas",
    "Bahrain",
    "Bangladesh",
    "Barbados",
    "Belarus",
    "Belgium",
    "Belize",
    "Benin",
    "Bhutan",
    "Bolivia",
    "Bosnia and Herzegovina",
    "Botswana",
    "Brazil",
    "Brunei",
    "Bulgaria",
    "Burkina Faso",
    "Burundi",
    "Cabo Verde",
    "Cambodia",
    "Cameroon",
    "Canada",
    "Central African Republic",
    "Chad",
    "Chile",
    "China",
    "Colombia",
    "Comoros",
    "Congo (Congo-Brazzaville)",
    "Costa Rica",
    "Croatia",
    "Cuba",
    "Cyprus",
    "Czech Republic",
    "Democratic Republic of the Congo",
    "Denmark",
    "Djibouti",
    "Dominica",
    "Dominican Republic",
    "Ecuador",
    "Egypt",
    "El Salvador",
    "Equatorial Guinea",
    "Eritrea",
    "Estonia",
    "Eswatini",
    "Ethiopia",
    "Fiji",
    "Finland",
    "France",
    "Gabon",
    "Gambia",
    "Georgia",
    "Germany",
    "Ghana",
    "Greece",
    "Grenada",
    "Guatemala",
    "Guinea",
    "Guinea-Bissau",
    "Guyana",
    "Haiti",
    "Honduras",
    "Hungary",
    "Iceland",
    "India",
    "Indonesia",
    "Iran",
    "Iraq",
    "Ireland",
    "Israel",
    "Italy",
    "Jamaica",
    "Japan",
    "Jordan",
    "Kazakhstan",
    "Kenya",
    "Kiribati",
    "Kuwait",
    "Kyrgyzstan",
    "Laos",
    "Latvia",
    "Lebanon",
    "Lesotho",
    "Liberia",
    "Libya",
    "Liechtenstein",
    "Lithuania",
    "Luxembourg",
    "Madagascar",
    "Malawi",
    "Malaysia",
    "Maldives",
    "Mali",
    "Malta",
    "Marshall Islands",
    "Mauritania",
    "Mauritius",
    "Mexico",
    "Micronesia",
    "Moldova",
    "Monaco",
    "Mongolia",
    "Montenegro",
    "Morocco",
    "Mozambique",
    "Myanmar",
    "Namibia",
    "Nauru",
    "Nepal",
    "Netherlands",
    "New Zealand",
    "Nicaragua",
    "Niger",
    "Nigeria",
    "North Korea",
    "North Macedonia",
    "Norway",
    "Oman",
    "Pakistan",
    "Palau",
    "Panama",
    "Papua New Guinea",
    "Paraguay",
    "Peru",
    "Philippines",
    "Poland",
    "Portugal",
    "Qatar",
    "Romania",
    "Russia",
    "Rwanda",
    "Saint Kitts and Nevis",
    "Saint Lucia",
    "Saint Vincent and the Grenadines",
    "Samoa",
    "San Marino",
    "Sao Tome and Principe",
    "Saudi Arabia",
    "Senegal",
    "Serbia",
    "Seychelles",
    "Sierra Leone",
    "Singapore",
    "Slovakia",
    "Slovenia",
    "Solomon Islands",
    "Somalia",
    "South Africa",
    "South Korea",
    "South Sudan",
    "Spain",
    "Sri Lanka",
    "Sudan",
    "Suriname",
    "Sweden",
    "Switzerland",
    "Syria",
    "Taiwan",
    "Tajikistan",
    "Tanzania",
    "Thailand",
    "Timor-Leste",
    "Togo",
    "Tonga",
    "Trinidad and Tobago",
    "Tunisia",
    "Turkey",
    "Turkmenistan",
    "Tuvalu",
    "Uganda",
    "Ukraine",
    "United Arab Emirates",
    "United Kingdom",
    "United States of America",
    "Uruguay",
    "Uzbekistan",
    "Vanuatu",
    "Vatican City",
    "Venezuela",
    "Vietnam",
    "Yemen",
    "Zambia",
    "Zimbabwe"
]




@login_required
def profile_view(request):
    user = request.user
    userprofile = UserProfile.objects.get(user_id = user)
    context ={
        "username": user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "Job_title": userprofile.Job_Title,
        "material_status": userprofile.Marital_Status,
        "DateofBirth": userprofile.Birth_date,
        "Gender": userprofile.Gender,
        "Phone_number": userprofile.Phone_number,
        "Address": userprofile.Address,
        "Country": userprofile.Country,
        "Region": userprofile.Region,
        "ZIP_Code": userprofile.ZIP_Code,
        "material_status_list":material_status_list,
        "gender_list":gender_list
        
    }
    return render(request,'userprofile/profile.html',context)

@login_required
def user_update(request):
    
    if request.method =='PUT':
        user = request.user
        username = user.username
        data = json.loads(request.body)
        first_name_data = data.get('first_name_data')
        last_name_data = data.get('last_name_data')
        Marital_Status = data.get('MS')
        gender = data.get('GENDER')
        job_title = data.get('JT')
        phone_number = data.get('PN')
        address = data.get('AD')
        country = data.get('country')
        Region = data.get('Region')
        email = data.get('email')
        zip_code = data.get('ZPC')
        change_password = data.get('change_password')
        confirm_change_password = data.get('confirm_change_password')
        
        
        if first_name_data:
            update_value = User.objects.get(username=username)
            update_value.first_name = first_name_data
            update_value.save()

        if last_name_data:
            update_value = User.objects.get(username=username)
            update_value.last_name = last_name_data
            update_value.save()
            print(last_name_data)

        if email:
            update_value = User.objects.get(username=username)
            update_value.email = email
            update_value.save()

        if change_password and confirm_change_password:
            if change_password == confirm_change_password:
                update_value = User.objects.get(username=username)
                update_value.set_password("change_password")
                update_value.save()

        if Marital_Status:
            update_value = UserProfile.objects.get(user_id=user)
            update_value.Marital_Status = Marital_Status
            update_value.save()
        
        if gender:
            update_value = UserProfile.objects.get(user_id=user)
            update_value.Gender = gender
            update_value.save()
        
        if job_title:
            update_value = UserProfile.objects.get(user_id=user)
            update_value.Job_Title = job_title
            update_value.save()
             
        if phone_number:
            update_value = UserProfile.objects.get(user_id=user)
            update_value.Phone_number = phone_number
            update_value.save()
        
        if address:
            update_value = UserProfile.objects.get(user_id=user)
            update_value.Address = address
            update_value.save()
        
        if country:
            update_value = UserProfile.objects.get(user_id=user)
            update_value.Country = country
            update_value.save()
        
        if Region:
            update_value = UserProfile.objects.get(user_id=user)
            update_value.Region = Region
            update_value.save()
        
        if zip_code:
            update_value = UserProfile.objects.get(user_id=user)
            update_value.ZIP_Code = zip_code
            update_value.save()
        
        return JsonResponse({'status': 'updated'})
    return JsonResponse({'error': 'Invalid method'}, status=405)
    

@login_required
def notifications_view(request):
    """Settings → Notifications: who gets emails, and which kinds."""
    from django.contrib import messages
    from django.core.exceptions import ValidationError
    from django.core.validators import validate_email
    from .models import NotificationEmail
    from . import notify

    user = request.user
    profile, _ = UserProfile.objects.get_or_create(user_id=user)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "add":
            email = (request.POST.get("email") or "").strip().lower()
            try:
                validate_email(email)
                NotificationEmail.objects.get_or_create(user_id=user, email=email)
                messages.success(request, f"{email} will get MoneyNut notifications.")
            except ValidationError:
                messages.error(request, "That doesn't look like an email address.")
        elif action == "remove":
            NotificationEmail.objects.filter(user_id=user, id=request.POST.get("id")).delete()
            messages.success(request, "Email removed.")
        elif action == "prefs":
            for field in ("notify_unusual", "notify_new_merchants", "notify_over_budget", "notify_bills"):
                setattr(profile, field, request.POST.get(field) == "on")
            profile.save()
            messages.success(request, "Notification settings saved.")
        elif action == "test":
            try:
                sent = notify.send_test(user)
                if sent:
                    messages.success(request, "Test email sent. Check your inbox (and spam folder).")
                else:
                    messages.error(request, "Add an email address first.")
            except Exception as exc:  # SMTP problems: show them instead of crashing
                messages.error(request, f"Couldn't send the email: {exc}")
        return redirect("notifications_view")
    return render(request, "userprofile/notifications.html", {
        "emails": NotificationEmail.objects.filter(user_id=user).order_by("email"),
        "profile": profile,
        "email_ready": notify.email_configured(),
        "isfamily": familyMemebers.objects.filter(user_id=user).exists(),
    })
