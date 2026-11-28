"""Demo people, invite codes, blog posts, comments and milestones for seed_data --with-users."""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from accounts import roles, services
from accounts.models import InviteCode, RoleRequest
from blog.models import Category, Comment, Post
from core.models import Milestone, Notification
from core.notify import notify

# username, role, first, last, organisation, job title, location code or region, bio
DEMO_USERS = [
    ("admin", roles.ADMIN, "Farhana", "Rahman", "ERIMS Secretariat", "System administrator", None,
     "Looks after accounts, access requests and the review of field updates."),
    ("manager", roles.MANAGER, "Kamal", "Hossain", "Department of Disaster Management", "Warehouse manager", "DHK-CW",
     "Runs the Dhaka Central Warehouse. Counts every pallet twice."),
    ("coordinator", roles.COORDINATOR, "Nusrat", "Jahan", "District Relief Office, Cox's Bazar",
     "Emergency response coordinator", "region:Cox's Bazar",
     "Coordinates cyclone preparedness for the coastal upazilas."),
    ("logistics", roles.LOGISTICS, "Arif", "Chowdhury", "Department of Disaster Management", "Logistics officer",
     "CTG-RD", "Plans and drives transfers out of the Chattogram depot."),
    ("procurement", roles.PROCUREMENT, "Sadia", "Islam", "Department of Disaster Management", "Procurement officer",
     None, "Buys what the depots can't supply and chases every delivery."),
    ("analyst", roles.ANALYST, "Tanvir", "Ahmed", "University disaster research group", "Research analyst", None,
     "Studies stock levels and expiry patterns across the network."),
    ("member", roles.COMMUNITY, "Rumana", "Akter", "", "", None,
     "Volunteer with a local youth group in Teknaf."),
]


def load_demo_users(stdout, password, locations):
    User = get_user_model()
    users = {}
    for username, role, first, last, org, job, place, bio in DEMO_USERS:
        user, created = User.objects.get_or_create(
            username=username,
            defaults={"first_name": first, "last_name": last, "email": f"{username}@erims.example"},
        )
        if created:
            user.set_password(password)
            if role == roles.ADMIN:
                user.is_superuser = True
            user.save()
            profile = user.profile
            profile.display_name = f"{first} {last}"
            profile.organization = org
            profile.designation = job
            profile.bio = bio
            if place and place.startswith("region:"):
                profile.region = place.split(":", 1)[1]
            elif place:
                profile.assigned_location = locations[place]
            if role in roles.STAFF_ROLES:
                profile.staff_id = f"DDM-{1000 + len(users)}"
            profile.save()
            # Back-date joining so profiles show different dates.
            User.objects.filter(pk=user.pk).update(date_joined=timezone.now() - timedelta(days=120 - len(users) * 9))
        services.set_role(user, role)
        users[username] = user
        stdout.write(f"  user '{username}' ({roles.LABELS[role]}) {'created' if created else 'already exists'}")

    # Someone waiting for approval, so the admin has something to review.
    applicant, created = User.objects.get_or_create(
        username="rahim", defaults={"first_name": "Rahim", "last_name": "Uddin", "email": "rahim@erims.example"}
    )
    if created:
        applicant.set_password(password)
        applicant.save()
        services.submit_role_request(
            applicant, role=roles.MANAGER,
            details={
                "organization": "Department of Disaster Management", "designation": "Assistant storekeeper",
                "staff_id": "DDM-2231", "assigned_location": locations["KHL-RD"], "region": "",
                "supervisor_name": "Md. Jalal Uddin", "supervisor_contact": "khulna.depot@ddm.example",
                "authority_reference": "", "fleet_reference": "", "purpose": "",
            },
        )
    users["rahim"] = applicant

    admin = users["admin"]
    for code, role, note in [("MNGR-2026", roles.MANAGER, "Demo: new warehouse manager"),
                             ("LOGI-2026", roles.LOGISTICS, "Demo: new logistics officer")]:
        InviteCode.objects.get_or_create(
            code=code,
            defaults={"role": role, "note": note, "created_by": admin,
                      "expires_at": timezone.now() + timedelta(days=365)},
        )
    stdout.write("  invite codes: MNGR-2026 (Inventory Manager), LOGI-2026 (Logistics Officer)")
    stdout.write(f"Demo users ready. Password for new users: {password}")
    return users


POSTS = [
    {
        "author": "coordinator", "category": "Field notes", "days": 2,
        "title": "Pre-positioning before the cyclone reaches Cox's Bazar",
        "excerpt": "Landfall is expected within 48 hours. Here is what is already at the relief centre, and what is on the way.",
        "body": (
            "The cyclone warning for the Cox's Bazar coast was raised this morning. Our response site is the relief "
            "centre in Cox's Bazar Sadar, and the readiness check shows rice and blankets already covered.\n\n"
            "Drinking water and first aid kits are short. The transfer plan pulls water from Chattogram and Dhaka, "
            "taking the batches that expire first, and leaves every depot above its own reorder level.\n\n"
            "Oral rehydration salts are the item transfers cannot fully cover. A procurement request has been raised, "
            "and we will post again when the order is placed."
        ),
    },
    {
        "author": "manager", "category": "Operations", "days": 9,
        "title": "Why we count stock by batch, not by total",
        "excerpt": "A single number per item hides expiry dates. Batches don't, and that changes which box leaves the shelf first.",
        "body": (
            "When stock was one number per item, a warehouse could hold 4,000 packs of ORS and not know that 2,500 of "
            "them expire in ten days.\n\n"
            "ERIMS keeps every receipt as a batch with its own expiry date. A dispatch takes the earliest-expiring "
            "batch first, so less is wasted. The alerts page lists everything expiring in the next 30 days.\n\n"
            "If a count doesn't match, record an adjustment with a reason. Never edit numbers directly: the audit "
            "trail is how we answer questions later."
        ),
    },
    {
        "author": "logistics", "category": "Operations", "days": 16,
        "title": "Moving water ahead of landfall: lessons from the last season",
        "excerpt": "Trucks are the bottleneck, not stock. Plan the transfer the day the warning is raised.",
        "body": (
            "Last season the depots held enough water. What was missing was time: transfers started after roads "
            "flooded.\n\n"
            "This year the readiness check gives us a transfer plan as soon as an emergency is recorded. Executing it "
            "moves every line at once, and if one move fails, none are saved, so the books never end up half done."
        ),
    },
    {
        "author": "admin", "category": "Announcements", "days": 30,
        "title": "Staff roles are now verified before access is granted",
        "excerpt": "Anyone can join to read and comment. Staff roles need work details checked by an admin, or an invite code.",
        "body": (
            "From today, choosing a staff role at sign-up sends a request to an admin. You give work details: your "
            "organisation, staff ID, where you work and a supervisor who can confirm it.\n\n"
            "If your organisation gave you an invite code, enter it and your role is approved immediately. Until "
            "then you can still read and comment as a Community member."
        ),
    },
]


def load_community_content(stdout, users):
    categories = {}
    for name in ["Field notes", "Operations", "Preparedness", "Announcements"]:
        categories[name], _ = Category.objects.get_or_create(name=name, defaults={"slug": name.lower().replace(" ", "-")})

    if not Milestone.objects.exists():
        today = timezone.localdate()
        Milestone.objects.bulk_create([
            Milestone(title="Readiness checks for every emergency", date=today - timedelta(days=20),
                      description="Each emergency now has a transfer plan and a list of what still needs buying."),
            Milestone(title="Batch-level tracking at all sites", date=today - timedelta(days=75),
                      description="Every receipt carries an expiry date, so earliest-expiring stock is used first."),
            Milestone(title="Five sites connected", date=today - timedelta(days=140),
                      description="Dhaka, Chattogram, Khulna, Sylhet and the Cox's Bazar relief centre share one database."),
            Milestone(title="Project started", date=date(today.year, 1, 15),
                      description="ERIMS began as a database course project on emergency supply readiness."),
        ])

    if Post.objects.exists():
        stdout.write("Blog posts already exist, so blog content was skipped.")
        return

    posts = {}
    for data in POSTS:
        published = timezone.now() - timedelta(days=data["days"], hours=3)
        post = Post.objects.create(
            title=data["title"], author=users[data["author"]], category=categories[data["category"]],
            excerpt=data["excerpt"], body=data["body"], status=Post.Status.PUBLISHED, published_at=published,
            reviewed_by=users["admin"], view_count=40 + data["days"] * 3,
        )
        Post.objects.filter(pk=post.pk).update(created_at=published)
        posts[data["author"]] = post

    pending = Post.objects.create(
        title="Expiry patterns in medical stock", author=users["analyst"], category=categories["Preparedness"],
        excerpt="Three depots hold ORS that expires before the monsoon ends. A first look at the numbers.",
        body="Medical supplies make up a small share of units but most of the expiry alerts.\n\n"
             "Exporting the transactions and the stock overview shows the pattern clearly.",
        status=Post.Status.PENDING,
    )
    notify([users["admin"]], verb=Notification.Verb.POST_PENDING, actor=users["analyst"],
           message=f"analyst sent “{pending.title}” for review.", url=pending.get_absolute_url())
    Post.objects.create(
        title="Supplier list for the coastal districts", author=users["procurement"],
        category=categories["Operations"], excerpt="Draft: suppliers who delivered on time last season.",
        body="Draft notes.", status=Post.Status.DRAFT,
    )

    def comment(post, who, body, parent=None, hours_ago=1):
        c = Comment.objects.create(post=post, author=users[who], body=body, parent=parent)
        when = timezone.now() - timedelta(hours=hours_ago)
        Comment.objects.filter(pk=c.pk).update(created_at=when, updated_at=when)
        return c

    cyclone = posts["coordinator"]
    c1 = comment(cyclone, "member", "Our youth group can help unload at the Teknaf shelter. Who should we contact?", hours_ago=30)
    c2 = comment(cyclone, "coordinator", "Thank you! Please come to the relief centre office tomorrow at 9. Bring ID.",
                 parent=c1, hours_ago=28)
    comment(cyclone, "member", "Will do. We'll be six people.", parent=c2, hours_ago=27)
    comment(cyclone, "logistics", "First trucks from Chattogram leave tonight.", hours_ago=20)

    batches = posts["manager"]
    c3 = comment(batches, "analyst", "Could we see the expiry alerts per category over time?", hours_ago=150)
    comment(batches, "manager", "The CSV export from Transactions has everything you need for that.", parent=c3,
            hours_ago=148)

    notify([users["coordinator"]], verb=Notification.Verb.COMMENT, actor=users["logistics"],
           message=f"logistics commented on “{cyclone.title}”.", url=cyclone.get_absolute_url() + "#comments")
    notify([users["member"]], verb=Notification.Verb.REPLY, actor=users["coordinator"],
           message=f"coordinator replied to your comment on “{cyclone.title}”.",
           url=cyclone.get_absolute_url() + f"#comment-{c2.pk}")
    stdout.write(f"{Post.objects.count()} posts and {Comment.objects.count()} comments loaded.")
