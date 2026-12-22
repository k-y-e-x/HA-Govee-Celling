"""One H60A4 per config entry."""
from homeassistant.config_entries import ConfigFlow
from homeassistant.helpers import entity_registry as er, selector
from ipaddress import IPv4Address, IPv4Network
import voluptuous as vol

DOMAIN = 'govee_ceiling'
LOCAL = 'govee_light_local'
_PRIVATE = tuple(map(IPv4Network, ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')))


def private_host(value):
    host = IPv4Address(value.strip())
    if not any(host in network for network in _PRIVATE):
        raise ValueError('Private IPv4 required')
    return str(host)


class GoveeCeilingConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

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
