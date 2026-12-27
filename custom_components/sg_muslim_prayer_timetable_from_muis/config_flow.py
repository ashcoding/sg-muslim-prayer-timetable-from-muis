import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
import homeassistant.helpers.config_validation as cv

from .const import (
    DOMAIN,
    DEFAULT_COLLECTION_ID,
    CONF_COLLECTION_ID,
    CONF_CUSTOM_DATASET_ID,
)


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for SG Muslim Prayer Timetable from MUIS."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Handle the initial step."""
        errors = {}
        if user_input is not None:
            return self.async_create_entry(
                title="SG Muslim Prayer Timetable from MUIS",
                data=user_input,
            )

        data_schema = vol.Schema({
            vol.Required(CONF_COLLECTION_ID, default=DEFAULT_COLLECTION_ID): cv.string,
        })

        return self.async_show_form(
            step_id="user",
            data_schema=data_schema,
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry):
        """Return the options flow handler."""
        return OptionsFlowHandler()


class OptionsFlowHandler(config_entries.OptionsFlow):
    """Handle options for SG Muslim Prayer Timetable from MUIS."""

    async def async_step_init(self, user_input=None):
        """Manage the integration options."""
        if user_input is not None:
            return self.async_create_entry(
                title="",
                data={
                    CONF_CUSTOM_DATASET_ID: user_input.get(
                        CONF_CUSTOM_DATASET_ID, ""
                    ).strip(),
                },
            )

        current_dataset_id = self.config_entry.options.get(CONF_CUSTOM_DATASET_ID, "")
        options_schema = vol.Schema({
            vol.Optional(
                CONF_CUSTOM_DATASET_ID, default=current_dataset_id
            ): cv.string,
        })

        return self.async_show_form(
            step_id="init",
            data_schema=options_schema,
        )
