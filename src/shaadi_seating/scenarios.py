"""Realistic Indian Wedding (Shaadi) scenario generator for testing & benchmarking."""

from __future__ import annotations

import random
from shaadi_seating.models import (
    AgeGroup,
    FamilySide,
    Gender,
    Guest,
    MobilityNeed,
    Relationship,
    RelationshipType,
    SeatFeature,
    Table,
    TableExclusivity,
    TableShape,
    VenueLayout,
)


def build_shaadi_scenario(
    num_guests: int = 250,
    seed: int = 42,
) -> tuple[list[Guest], list[Relationship], VenueLayout]:
    """Generate a realistic 200-500 guest Indian Shaadi dataset with all real-world constraints."""
    rng = random.Random(seed)
    guests: list[Guest] = []
    relationships: list[Relationship] = []

    # 1. Build Venue with capacity ~15% above num_guests
    target_cap = int(num_guests * 1.15) + 12
    tables: list[Table] = []

    # Head Table (Bride, Groom, Parents)
    tables.append(
        Table(
            id="T_HEAD",
            name="Mandap Head Table",
            shape=TableShape.HEAD_TABLE,
            capacity=8,
            center_x=0.0,
            center_y=15.0,
            prestige_score=10,
            near_stage_score=10,
            quiet_score=6,
        )
    )
    cap_so_far = 8

    # VIP, Bride-only, Groom-only, Quiet Elder, Exit-adjacent, and General tables
    t_idx = 1
    while cap_so_far < target_cap:
        row = (t_idx - 1) // 6
        col = (t_idx - 1) % 6
        cx = (col - 2.5) * 7.0
        cy = 10.0 - row * 6.5

        exclusivity = TableExclusivity.OPEN
        prestige = max(2, 9 - row)
        quiet = 5 + (row // 2) * 2
        near_stage = max(1, 10 - row * 2)
        near_exit = 9 if row >= 3 and col in (0, 5) else 3
        near_restroom = 9 if col == 5 and row >= 2 else 4
        near_buffet = 9 if col == 0 and row in (1, 2) else 4

        if t_idx in (1, 2):
            exclusivity = TableExclusivity.VIP_ONLY
            name = f"VIP Table {t_idx}"
            prestige = 9
        elif t_idx == 3:
            exclusivity = TableExclusivity.BRIDE_ONLY
            name = "Bride Family Table"
        elif t_idx == 4:
            exclusivity = TableExclusivity.GROOM_ONLY
            name = "Groom Family Table"
        elif row >= 3 and col == 5:
            name = f"Elder Quiet {t_idx}"
            quiet = 10
        else:
            name = f"Banquet Table {t_idx}"

        cap = 10 if t_idx % 4 != 0 else 8
        shape = TableShape.ROUND if cap == 10 else TableShape.RECTANGULAR
        tables.append(
            Table(
                id=f"T{t_idx:02d}",
                name=name,
                shape=shape,
                capacity=cap,
                center_x=cx,
                center_y=cy,
                exclusivity=exclusivity,
                prestige_score=prestige,
                near_stage_score=min(10, near_stage),
                near_exit_score=min(10, near_exit),
                near_restroom_score=min(10, near_restroom),
                near_buffet_score=min(10, near_buffet),
                quiet_score=min(10, quiet),
            )
        )
        cap_so_far += cap
        t_idx += 1

    venue = VenueLayout(
        name=f"Royal Shaadi Banquet ({num_guests} Guests)",
        tables=tables,
        stage_pos=(0.0, 20.0),
        buffet_pos=(-22.0, 2.0),
        exit_positions=[(-20.0, -16.0), (20.0, -16.0)],
        restroom_positions=[(20.0, -10.0)],
        speaker_positions=[(-6.0, 17.0), (6.0, 17.0)],
        ac_vent_positions=[(0.0, 5.0), (12.0, 5.0)],
    )

    # 2. Core Locked Guests (Bride, Groom, Parents)
    core = [
        Guest(id="G_BRIDE", name="Ananya (Bride)", side=FamilySide.BRIDE, gender=Gender.FEMALE,
              age_group=AgeGroup.YOUNG_ADULT, is_vip=True, vip_tier=5, locked_seat_id="T_HEAD_S4"),
        Guest(id="G_GROOM", name="Rohan (Groom)", side=FamilySide.GROOM, gender=Gender.MALE,
              age_group=AgeGroup.YOUNG_ADULT, is_vip=True, vip_tier=5, locked_seat_id="T_HEAD_S5"),
        Guest(id="G_B_MOM", name="Sunita (Bride Mom)", side=FamilySide.BRIDE, gender=Gender.FEMALE,
              age_group=AgeGroup.ADULT, is_vip=True, vip_tier=4, locked_table_id="T_HEAD"),
        Guest(id="G_B_DAD", name="Rajesh (Bride Dad)", side=FamilySide.BRIDE, gender=Gender.MALE,
              age_group=AgeGroup.ADULT, is_vip=True, vip_tier=4, locked_table_id="T_HEAD"),
        Guest(id="G_G_MOM", name="Meera (Groom Mom)", side=FamilySide.GROOM, gender=Gender.FEMALE,
              age_group=AgeGroup.ADULT, is_vip=True, vip_tier=4, locked_table_id="T_HEAD"),
        Guest(id="G_G_DAD", name="Vikram (Groom Dad)", side=FamilySide.GROOM, gender=Gender.MALE,
              age_group=AgeGroup.ADULT, is_vip=True, vip_tier=4, locked_table_id="T_HEAD"),
    ]
    guests.extend(core)

    # 3. Feuding Uncles (Hard DO_NOT_SIT_TOGETHER with min_table_distance)
    guests.append(
        Guest(id="G_UNCLE_A", name="Chacha Harish", side=FamilySide.GROOM, gender=Gender.MALE,
              age_group=AgeGroup.ELDER, languages=["Punjabi", "Hindi"], community="Punjabi")
    )
    guests.append(
        Guest(id="G_UNCLE_B", name="Mama Suresh", side=FamilySide.BRIDE, gender=Gender.MALE,
              age_group=AgeGroup.ELDER, languages=["Gujarati", "Hindi"], community="Gujarati")
    )
    relationships.append(
        Relationship(
            guest_a="G_UNCLE_A",
            guest_b="G_UNCLE_B",
            rel_type=RelationshipType.DO_NOT_SIT_TOGETHER,
            min_table_distance=10.0,
            notes="Long-standing property dispute",
        )
    )

    # 4. Grandparents (Wheelchair / Walker / Quiet / Restroom)
    guests.append(
        Guest(id="G_DADI", name="Dadi Savitri", side=FamilySide.GROOM, gender=Gender.FEMALE,
              age_group=AgeGroup.SENIOR_ELDER, mobility=MobilityNeed.WHEELCHAIR,
              conservative_elder=True, languages=["Hindi"])
    )
    guests.append(
        Guest(id="G_NANA", name="Nana Prabhakar", side=FamilySide.BRIDE, gender=Gender.MALE,
              age_group=AgeGroup.SENIOR_ELDER, mobility=MobilityNeed.WALKER,
              conservative_elder=True, languages=["Gujarati", "Hindi"])
    )

    # 5. Young Mother + Toddler (must sit together & adjacent!)
    guests.append(
        Guest(id="G_MAMA_1", name="Priya (Cousin Mom)", side=FamilySide.BRIDE, gender=Gender.FEMALE,
              age_group=AgeGroup.ADULT, languages=["Gujarati", "English"])
    )
    guests.append(
        Guest(id="G_TODDLER_1", name="Aarav (Toddler)", side=FamilySide.BRIDE, gender=Gender.MALE,
              age_group=AgeGroup.INFANT_TODDLER, guardian_id="G_MAMA_1", languages=["Gujarati"])
    )

    # 5b. Drunk Womanizer Risk Guest (hard 3.5m safety buffer: no women in nearby/back-of-chair seats)
    guests.append(
        Guest(id="G_BUNTY_RISK", name="Bunty (Drunk Risk)", side=FamilySide.GROOM, gender=Gender.MALE,
              age_group=AgeGroup.ADULT, alcohol_consumer=True, is_womanizer_risk=True,
              family_group_id="Groom Friends", family_role="Friend")
    )

    # 6. Populate remaining guests with couples, cousins, friends, VIPs, early leavers
    langs = ["Hindi", "Punjabi", "Gujarati", "Marathi", "Tamil"]
    comms = ["Punjabi", "Gujarati", "Marwari", "Maharashtrian", "SouthIndian"]
    male_first = [
        "Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Sai", "Reyansh", "Ayaan",
        "Krishna", "Ishaan", "Shaurya", "Atharv", "Kabir", "Rishi", "Karan", "Nikhil",
        "Rohan", "Siddharth", "Varun", "Manish", "Deepak", "Sandeep", "Amit", "Rahul",
    ]
    female_first = [
        "Aadhya", "Ananya", "Diya", "Pari", "Saanvi", "Aaradhya", "Navya", "Myra",
        "Kavya", "Ira", "Meera", "Neha", "Pooja", "Riya", "Shruti", "Sneha",
        "Tanvi", "Vidya", "Nandini", "Kriti", "Swati", "Bhavna", "Gauri", "Simran",
    ]
    last_names = [
        "Sharma", "Patel", "Malhotra", "Mehta", "Kapoor", "Desai", "Kulkarni",
        "Iyer", "Nair", "Agarwal", "Joshi", "Verma", "Bhatia", "Gupta", "Shah",
    ]

    cousin_ids: list[str] = []
    friend_ids: list[str] = []

    # Define realistic Indian joint-family templates
    family_templates = [
        ("Tauji's Family", [("Tauji", Gender.MALE, AgeGroup.ELDER), ("Taiji", Gender.FEMALE, AgeGroup.ELDER),
                            ("Cousin Brother", Gender.MALE, AgeGroup.YOUNG_ADULT), ("Cousin Sister", Gender.FEMALE, AgeGroup.YOUNG_ADULT)]),
        ("Chacha's Family", [("Chacha", Gender.MALE, AgeGroup.ADULT), ("Chachi", Gender.FEMALE, AgeGroup.ADULT),
                             ("Cousin Brother", Gender.MALE, AgeGroup.YOUNG_ADULT), ("Cousin Sister", Gender.FEMALE, AgeGroup.CHILD)]),
        ("Mama's Family", [("Mama", Gender.MALE, AgeGroup.ADULT), ("Mami", Gender.FEMALE, AgeGroup.ADULT),
                           ("Cousin Sister", Gender.FEMALE, AgeGroup.YOUNG_ADULT), ("Cousin Brother", Gender.MALE, AgeGroup.YOUNG_ADULT)]),
        ("Bua's Family", [("Bua", Gender.FEMALE, AgeGroup.ELDER), ("Fufaji", Gender.MALE, AgeGroup.ELDER),
                          ("Cousin Sister", Gender.FEMALE, AgeGroup.ADULT), ("Cousin Brother", Gender.MALE, AgeGroup.ADULT)]),
        ("Mausi's Family", [("Mausi", Gender.FEMALE, AgeGroup.ADULT), ("Mausaji", Gender.MALE, AgeGroup.ADULT),
                            ("Cousin Brother", Gender.MALE, AgeGroup.YOUNG_ADULT), ("Cousin Sister", Gender.FEMALE, AgeGroup.YOUNG_ADULT)]),
    ]

    idx = len(guests) + 1
    fam_num = 1
    while len(guests) < num_guests:
        side = FamilySide.BRIDE if fam_num % 2 == 0 else FamilySide.GROOM
        lang = langs[fam_num % len(langs)]
        comm = comms[fam_num % len(comms)]
        surname = last_names[fam_num % len(last_names)]

        # Create a 4-person joint family unit (70% of guests)
        if len(guests) + 4 <= num_guests and fam_num % 5 != 0:
            tpl_name, members = family_templates[fam_num % len(family_templates)]
            fam_id = f"{side.value.title()} {tpl_name} #{fam_num} ({surname})"
            head_pair_ids: list[str] = []
            for m_i, (role, gender, age) in enumerate(members):
                first = female_first[(idx + m_i) % len(female_first)] if gender == Gender.FEMALE else male_first[(idx + m_i) % len(male_first)]
                g = Guest(
                    id=f"G_{idx:03d}",
                    name=f"{first} {surname}",
                    side=side,
                    gender=gender,
                    age_group=age,
                    mobility=MobilityNeed.LIMITED_MOBILITY if (age == AgeGroup.ELDER and rng.random() < 0.2) else MobilityNeed.NONE,
                    languages=[lang, "Hindi"],
                    community=comm,
                    family_group_id=fam_id,
                    family_role=role,
                    alcohol_consumer=(gender == Gender.MALE and age == AgeGroup.YOUNG_ADULT and rng.random() < 0.35),
                    conservative_elder=(age == AgeGroup.ELDER and rng.random() < 0.5),
                    must_leave_early=(m_i == 0 and fam_num % 6 == 0),
                )
                guests.append(g)
                if m_i < 2:
                    head_pair_ids.append(g.id)
                if age == AgeGroup.YOUNG_ADULT and len(cousin_ids) < 8 and side == FamilySide.BRIDE:
                    cousin_ids.append(g.id)
                idx += 1

            # Link the parents of this family unit as spouses (most sit apart in traditional families, some together)
            if len(head_pair_ids) == 2:
                relationships.append(
                    Relationship(
                        guest_a=head_pair_ids[0],
                        guest_b=head_pair_ids[1],
                        rel_type=RelationshipType.SPOUSE,
                        prefer_together=(fam_num % 3 == 0),
                    )
                )
            fam_num += 1
            continue

        # VIP / Friend / Individual guest for the remaining slots
        roll = rng.random()
        is_vip = roll < 0.25
        age = AgeGroup.YOUNG_ADULT if not is_vip else AgeGroup.ADULT
        is_female = idx % 2 == 1
        first = female_first[(idx // 2) % len(female_first)] if is_female else male_first[(idx // 2) % len(male_first)]
        g = Guest(
            id=f"G_{idx:03d}",
            name=f"{first} {surname}",
            side=side,
            gender=Gender.FEMALE if is_female else Gender.MALE,
            age_group=age,
            languages=[lang, "Hindi"],
            community=comm,
            family_group_id=f"Friends & VIPs ({side.value.title()})" if not is_vip else "VIP Circle",
            family_role="VIP Guest" if is_vip else "Friend",
            is_vip=is_vip,
            vip_tier=rng.choice([2, 3, 4]) if is_vip else 0,
            alcohol_consumer=(age == AgeGroup.YOUNG_ADULT and rng.random() < 0.4),
        )
        guests.append(g)
        if not is_vip and len(friend_ids) < 8:
            friend_ids.append(g.id)
        idx += 1
        fam_num += 1

    # Link cousin cluster & friend cluster
    for i in range(len(cousin_ids) - 1):
        relationships.append(
            Relationship(
                guest_a=cousin_ids[i],
                guest_b=cousin_ids[i + 1],
                rel_type=RelationshipType.COUSIN_GROUP,
                weight=70,
            )
        )
    for i in range(len(friend_ids) - 1):
        relationships.append(
            Relationship(
                guest_a=friend_ids[i],
                guest_b=friend_ids[i + 1],
                rel_type=RelationshipType.FRIEND_GROUP,
                weight=55,
            )
        )

    return guests, relationships, venue
