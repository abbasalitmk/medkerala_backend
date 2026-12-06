from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.accounts.models import User
from apps.ambulances.models import Ambulance, AmbulanceProvider, ProviderStaff
from apps.locations.models import District


class Command(BaseCommand):
    help = "Seed demo ambulance providers, drivers, and ambulances for dev/demo."

    def handle(self, *args, **options):
        ekm = District.objects.filter(code="EKM").first()
        kkd = District.objects.filter(code="KKD").first() or ekm
        tvm = District.objects.filter(code="TVM").first() or ekm
        if ekm is None:
            self.stderr.write("Load districts fixture first.")
            return

        providers_spec = [
            ("Kochi Rapid EMS", "private", ekm, "+914842301080", "Kaloor, Kochi"),
            ("Malabar LifeCare Ambulances", "ngo", kkd, "+914952701080", "Mavoor Rd, Kozhikode"),
            ("Travancore Emergency Fleet", "private", tvm, "+914712401080", "Pattom, TVM"),
        ]
        providers = []
        for name, ptype, dist, phone, addr in providers_spec:
            p, _ = AmbulanceProvider.objects.get_or_create(
                name=name,
                defaults={
                    "provider_type": ptype,
                    "district": dist,
                    "phone": phone,
                    "address": addr,
                    "is_verified": True,
                    "is_active": True,
                },
            )
            providers.append(p)

        demo_vehicles = [
            (0, "KL-07-AB-1001", "als", 9.9816, 76.2673),
            (0, "KL-07-AB-1002", "bls", 10.0159, 76.3419),
            (0, "KL-07-AB-1003", "patient_transport", 9.9658, 76.2999),
            (0, "KL-07-AB-1004", "neonatal", 10.0439, 76.2712),
            (1, "KL-11-CD-2001", "als", 11.2588, 75.7804),
            (1, "KL-11-CD-2002", "bls", 11.2722, 75.8370),
            (1, "KL-11-CD-2003", "als", 11.2450, 75.7900),
            (2, "KL-01-EF-3001", "als", 8.5241, 76.9366),
            (2, "KL-01-EF-3002", "bls", 8.5021, 76.9437),
            (2, "KL-01-EF-3003", "patient_transport", 8.5400, 76.9200),
        ]

        now = timezone.now()
        for idx, (p_idx, reg, vtype, lat, lng) in enumerate(demo_vehicles, start=1):
            phone = f"+9198000010{idx:02d}"
            driver, _ = User.objects.get_or_create(
                phone=phone,
                defaults={
                    "full_name": f"Demo Driver {idx}",
                    "role": User.Role.AMBULANCE_DRIVER,
                    "is_phone_verified": True,
                    "is_active": True,
                },
            )
            provider = providers[p_idx]
            ProviderStaff.objects.get_or_create(
                user=driver,
                defaults={
                    "provider": provider,
                    "staff_role": ProviderStaff.StaffRole.DRIVER,
                    "is_active": True,
                },
            )
            Ambulance.objects.update_or_create(
                registration_number=reg,
                defaults={
                    "provider": provider,
                    "vehicle_type": vtype,
                    "driver": driver,
                    "status": Ambulance.Status.AVAILABLE,
                    "current_location": Point(x=lng, y=lat, srid=4326),
                    "last_location_at": now,
                    "is_verified": True,
                    "is_active": True,
                    "equipment": ["oxygen", "stretcher"],
                },
            )

        self.stdout.write(self.style.SUCCESS("Seeded 3 providers and 10 demo ambulances."))
