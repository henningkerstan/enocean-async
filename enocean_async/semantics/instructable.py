"""Stable semantic action constants for commands sent to devices."""

from enum import StrEnum


class Instructable(StrEnum):
    """Stable names for actions that can be commanded to devices.

    These are the canonical identifiers for things you can command a device to do —
    independent of the EEP spec field IDs. Analogous to Observable but for the
    send direction.
    """

    # Cover control (D2-05, A5-38-08 CMD 0x07)
    COVER_SET_POSITION_AND_ANGLE = "cover_set_position_and_angle"
    COVER_STOP = "cover_stop"
    COVER_QUERY_POSITION_AND_ANGLE = "cover_query_position_and_angle"
    COVER_OPEN = "cover_open"
    COVER_CLOSE = "cover_close"
    COVER_SET_PARAMETERS = "cover_set_parameters"

    # Central command — lighting (A5-38-08 CMD 0x01, 0x02)
    CENTRAL_SWITCH = "central_switch"
    CENTRAL_DIM = "central_dim"
    CENTRAL_DIM_OFF = "central_dim_off"

    # Fan control (D2-20-02)
    SET_FAN_SPEED = "set_fan_speed"

    # Valve actuators (A5-20-01)
    SET_VALVE_POSITION = "set_valve_position"
    SET_VALVE_SETPOINT = "set_valve_setpoint"
    SET_VALVE_SERVICE = "set_valve_service"

    # Electronic switches and dimmers (D2-01)
    SET_SWITCH_OUTPUT = "set_switch_output"
    QUERY_ACTUATOR_STATUS = "query_actuator_status"
    QUERY_ACTUATOR_MEASUREMENT = "query_actuator_measurement"

    # Device commissioning
    LEARN_TELEGRAM = "learn_telegram"

    # Gateway learning mode
    LEARNING_TOGGLE = "learning_toggle"
