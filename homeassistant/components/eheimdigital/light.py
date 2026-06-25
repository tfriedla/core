"""EHEIM Digital lights."""

from typing import Any, override

from eheimdigital.classic_led_ctrl import EheimDigitalClassicLEDControl
from eheimdigital.device import EheimDigitalDevice
from eheimdigital.types import EheimDigitalDataMissingError, LightMode

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_EFFECT,
    EFFECT_OFF,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util.color import brightness_to_value, value_to_brightness

from .const import EFFECT_DAYCL_MODE, EFFECT_TO_LIGHT_MODE
from .coordinator import EheimDigitalConfigEntry, EheimDigitalUpdateCoordinator
from .entity import EheimDigitalEntity, exception_handler

BRIGHTNESS_SCALE = (1, 100)

# Coordinator is used to centralize the data updates
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EheimDigitalConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up callbacks for the coordinator to add lights as devices are found."""
    coordinator = entry.runtime_data

    def async_setup_device_entities(
        device_address: dict[str, EheimDigitalDevice],
    ) -> None:
        """Set up the light entities for one or multiple devices."""
        entities: list[LightEntity] = []
        for device in device_address.values():
            if isinstance(device, EheimDigitalClassicLEDControl):
                has_channel = False
                for channel, channel_config in enumerate(device.tankconfig):
                    if len(channel_config) > 0:
                        has_channel = True
                        entities.append(
                            EheimDigitalClassicLEDControlLight(
                                coordinator, device, channel
                            )
                        )
                        coordinator.known_devices.add(device.mac_address)
                if has_channel:
                    entities.append(
                        EheimDigitalClassicLEDControlMasterLight(coordinator, device)
                    )

        async_add_entities(entities)

    coordinator.add_platform_callback(async_setup_device_entities)
    async_setup_device_entities(coordinator.hub.devices)


class EheimDigitalClassicLEDControlLight(
    EheimDigitalEntity[EheimDigitalClassicLEDControl], LightEntity
):
    """Represent a EHEIM Digital classicLEDcontrol light."""

    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_effect_list = [EFFECT_DAYCL_MODE]
    _attr_supported_features = LightEntityFeature.EFFECT
    _attr_translation_key = "channel"

    def __init__(
        self,
        coordinator: EheimDigitalUpdateCoordinator,
        device: EheimDigitalClassicLEDControl,
        channel: int,
    ) -> None:
        """Initialize an EHEIM Digital classicLEDcontrol light entity."""
        super().__init__(coordinator, device)
        self._channel = channel
        self._attr_translation_placeholders = {"channel_id": str(channel)}
        self._attr_unique_id = f"{self._device_address}_{channel}"
        self._async_update_attrs()

    @property
    @override
    def available(self) -> bool:
        """Return whether the entity is available."""
        return super().available and self._device.light_level[self._channel] is not None

    @exception_handler
    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on the light."""
        if ATTR_EFFECT in kwargs:
            await self._device.set_light_mode(EFFECT_TO_LIGHT_MODE[kwargs[ATTR_EFFECT]])
            return
        if ATTR_BRIGHTNESS in kwargs:
            await self._device.turn_on(
                int(brightness_to_value(BRIGHTNESS_SCALE, kwargs[ATTR_BRIGHTNESS])),
                self._channel,
            )

    @exception_handler
    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off the light."""
        await self._device.turn_off(self._channel)

    @override
    def _async_update_attrs(self) -> None:
        light_level = self._device.light_level[self._channel]

        self._attr_is_on = light_level > 0 if light_level is not None else None
        self._attr_brightness = (
            value_to_brightness(BRIGHTNESS_SCALE, light_level)
            if light_level is not None
            else None
        )
        self._attr_effect = (
            EFFECT_DAYCL_MODE
            if self._device.light_mode == LightMode.DAYCL_MODE
            else EFFECT_OFF
        )


class EheimDigitalClassicLEDControlMasterLight(
    EheimDigitalEntity[EheimDigitalClassicLEDControl], LightEntity
):
    """Represent a master light controlling the brightness of all channels at once."""

    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_translation_key = "master"

    def __init__(
        self,
        coordinator: EheimDigitalUpdateCoordinator,
        device: EheimDigitalClassicLEDControl,
    ) -> None:
        """Initialize an EHEIM Digital master light entity."""
        super().__init__(coordinator, device)
        self._attr_unique_id = f"{self._device_address}_master"
        self._async_update_attrs()

    def _active_levels(self) -> list[int]:
        """Return the light levels of all active channels."""
        try:
            return [level for level in self._device.light_level if level is not None]
        except EheimDigitalDataMissingError:
            return []

    @property
    @override
    def available(self) -> bool:
        """Return whether the entity is available."""
        try:
            has_data = any(level is not None for level in self._device.light_level)
        except EheimDigitalDataMissingError:
            return False
        return super().available and has_data

    @exception_handler
    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Set the brightness of all channels at once."""
        if ATTR_BRIGHTNESS in kwargs:
            value = int(brightness_to_value(BRIGHTNESS_SCALE, kwargs[ATTR_BRIGHTNESS]))
        else:
            value = BRIGHTNESS_SCALE[1]
        for channel, channel_config in enumerate(self._device.tankconfig):
            if len(channel_config) > 0:
                await self._device.turn_on(value, channel)

    @exception_handler
    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off all channels."""
        for channel, channel_config in enumerate(self._device.tankconfig):
            if len(channel_config) > 0:
                await self._device.turn_off(channel)

    @override
    def _async_update_attrs(self) -> None:
        levels = self._active_levels()
        if not levels:
            self._attr_is_on = None
            self._attr_brightness = None
            return
        max_level = max(levels)
        self._attr_is_on = max_level > 0
        self._attr_brightness = (
            value_to_brightness(BRIGHTNESS_SCALE, max_level) if max_level > 0 else 0
        )
