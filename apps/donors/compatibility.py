from apps.core.serializers import BloodGroup

RED_CELL_COMPAT: dict[str, list[str]] = {
    BloodGroup.O_NEG: [BloodGroup.O_NEG],
    BloodGroup.O_POS: [BloodGroup.O_POS, BloodGroup.O_NEG],
    BloodGroup.A_NEG: [BloodGroup.A_NEG, BloodGroup.O_NEG],
    BloodGroup.A_POS: [BloodGroup.A_POS, BloodGroup.A_NEG, BloodGroup.O_POS, BloodGroup.O_NEG],
    BloodGroup.B_NEG: [BloodGroup.B_NEG, BloodGroup.O_NEG],
    BloodGroup.B_POS: [BloodGroup.B_POS, BloodGroup.B_NEG, BloodGroup.O_POS, BloodGroup.O_NEG],
    BloodGroup.AB_NEG: [
        BloodGroup.AB_NEG,
        BloodGroup.A_NEG,
        BloodGroup.B_NEG,
        BloodGroup.O_NEG,
    ],
    BloodGroup.AB_POS: [
        BloodGroup.AB_POS,
        BloodGroup.AB_NEG,
        BloodGroup.A_POS,
        BloodGroup.A_NEG,
        BloodGroup.B_POS,
        BloodGroup.B_NEG,
        BloodGroup.O_POS,
        BloodGroup.O_NEG,
    ],
}

# Plasma/FFP compatibility (reverse of red cell; Rh ignored per architecture §5.2)
PLASMA_COMPAT: dict[str, list[str]] = {
    BloodGroup.O_NEG: list(BloodGroup.values),
    BloodGroup.O_POS: list(BloodGroup.values),
    BloodGroup.A_NEG: [
        BloodGroup.A_POS,
        BloodGroup.A_NEG,
        BloodGroup.AB_POS,
        BloodGroup.AB_NEG,
    ],
    BloodGroup.A_POS: [
        BloodGroup.A_POS,
        BloodGroup.A_NEG,
        BloodGroup.AB_POS,
        BloodGroup.AB_NEG,
    ],
    BloodGroup.B_NEG: [
        BloodGroup.B_POS,
        BloodGroup.B_NEG,
        BloodGroup.AB_POS,
        BloodGroup.AB_NEG,
    ],
    BloodGroup.B_POS: [
        BloodGroup.B_POS,
        BloodGroup.B_NEG,
        BloodGroup.AB_POS,
        BloodGroup.AB_NEG,
    ],
    BloodGroup.AB_NEG: [BloodGroup.AB_POS, BloodGroup.AB_NEG],
    BloodGroup.AB_POS: [BloodGroup.AB_POS, BloodGroup.AB_NEG],
}


def compatible_donor_groups(recipient_group: str, component: str = "whole_blood") -> list[str]:
    """Return compatible donor blood groups in priority order for a recipient & component."""
    if component in ("ffp", "cryo"):
        return PLASMA_COMPAT.get(recipient_group, [recipient_group])
    return RED_CELL_COMPAT.get(recipient_group, [recipient_group])


def compatible_recipient_groups(donor_group: str) -> list[str]:
    """Return recipient groups that can receive red cells/whole blood from donor_group."""
    return [recipient for recipient, donors in RED_CELL_COMPAT.items() if donor_group in donors]
