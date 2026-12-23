"""One H60A4 per config entry."""
import re

from homeassistant.config_entries import ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er, selector
from ipaddress import IPv4Address, IPv4Network
import voluptuous as vol

from . import BLE_NAME, DOMAIN

LOCAL = 'govee_light_local'
_PRIVATE = tuple(map(IPv4Network, ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')))


def private_host(value):
    host = IPv4Address(value.strip())
    if not any(host in network for network in _PRIVATE):
        raise ValueError('Private IPv4 required')
    return str(host)


class GoveeCeilingConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return GoveeCeilingOptionsFlow()

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            name = user_input['name'].strip()
            try:
                host = private_host(user_input['host'])
            except ValueError:
                errors['host'] = 'host'
            registry = er.async_get(self.hass)
            backing = registry.async_get(user_input['backing'])
            device = None
            if backing and backing.device_id:
                from homeassistant.helpers import device_registry as dr
                device = dr.async_get(self.hass).async_get(backing.device_id)
            if not backing or backing.platform != LOCAL or not device or 'H60A4' not in (device.model, device.model_id):
                errors['backing'] = 'backing'
            if not name:
                errors['name'] = 'name'
            if not errors:
                await self.async_set_unique_id(backing.id)
                self._abort_if_unique_id_configured()
                if any(entry.data['host']==host for entry in self._async_current_entries()):
                    return self.async_abort(reason='duplicate_host')
                return self.async_create_entry(title=name, data={'host':host,'backing':backing.entity_id,'backing_id':backing.id})
        schema = vol.Schema({vol.Required('name'): str, vol.Required('host'): str,
            vol.Required('backing'): selector.EntitySelector(selector.EntitySelectorConfig(domain='light', integration=LOCAL))})
        return self.async_show_form(step_id='user', data_schema=schema, errors=errors)

class GoveeCeilingOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input=None):
        errors = {}
        if user_input is not None:
            name = user_input.get(BLE_NAME, '').strip().upper()
            if name and not re.fullmatch(r'GVH60A4[0-9A-F]{4}', name):
                errors[BLE_NAME] = 'invalid_ble_name'
            elif name and any(
                entry.entry_id != self.config_entry.entry_id and entry.options.get(BLE_NAME) == name
                for entry in self.hass.config_entries.async_entries(DOMAIN)
            ):
                errors[BLE_NAME] = 'duplicate_ble_name'
            else:
                return self.async_create_entry(title='', data={BLE_NAME: name} if name else {})

        schema = self.add_suggested_values_to_schema(
            vol.Schema({vol.Optional(BLE_NAME): str}),
            self.config_entry.options if user_input is None else user_input,
        )
        return self.async_show_form(step_id='init', data_schema=schema, errors=errors)
