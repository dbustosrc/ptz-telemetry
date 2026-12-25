"""Native lifecycle and stable-action regression coverage, with device IO mocked."""
import asyncio
from datetime import datetime, timedelta, timezone
import importlib.util
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch


@unittest.skipUnless(importlib.util.find_spec("homeassistant"), "requires Home Assistant")
class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import ptz_telemetry as integration
        from homeassistant.core import HomeAssistant
        from ptz_telemetry.monitor import Position
        self.integration = integration
        self.hass = HomeAssistant('/__ptz_native_test_memory_only__')
        self.hass.config_entries = SimpleNamespace(async_forward_entry_setups=AsyncMock(),
            async_unload_platforms=AsyncMock(return_value=True))
        self.position = Position(100, 200, datetime.now(timezone.utc))
        self.reader = SimpleNamespace(async_open=AsyncMock(return_value=self.position),
            async_read=AsyncMock(side_effect=lambda: Position(100, 200, datetime.now(timezone.utc))),
            async_close=AsyncMock())
        self.entry = SimpleNamespace(entry_id='test_entry', data={'host':'invalid.example',
            'username':'fake','password':'fake','baichuan_port':9000,'connection':'tcp','channel':0})
        from ptz_telemetry.const import CONF_BAICHUAN_PORT, CONF_CHANNEL, CONF_CONNECTION
        self.entry.data.update({CONF_BAICHUAN_PORT:9000,CONF_CHANNEL:0,CONF_CONNECTION:'tcp'})
        self.registry = MagicMock()
        self.registry.async_get.side_effect = lambda entity: SimpleNamespace(platform='ptz_telemetry',config_entry_id='test_entry') if entity=='sensor.test_ptz' else None
        self.reader_patch = patch.object(integration,'ReolinkPositionReader',return_value=self.reader)
        self.registry_patch = patch('ptz_telemetry.services.er.async_get',return_value=self.registry)
        self.reader_patch.start();self.registry_patch.start()
        await integration.async_setup(self.hass,{})

    async def asyncTearDown(self):
        self.reader_patch.stop();self.registry_patch.stop()
        await self.hass.async_stop(force=True)

    async def loaded(self):
        await self.integration.async_setup_entry(self.hass,self.entry)
        runtime=self.hass.data['ptz_telemetry']['test_entry']
        runtime.sensor=SimpleNamespace(entity_id='sensor.test_ptz',async_write_ha_state=MagicMock())
        return runtime

    async def call(self, service='confirm_destination', **extra):
        data={'entity_id':'sensor.test_ptz'}
        if service=='confirm_destination':data.update(pan=100,tilt=200,interval=.1,timeout=1,destination='test')
        data.update(extra)
        return await self.hass.services.async_call('ptz_telemetry',service,data,blocking=True,return_response=True)

    async def test_actions_exist_before_entry(self):
        for name in ['check_ready','confirm_destination']:
            self.assertTrue(self.hass.services.has_service('ptz_telemetry',name))
        self.assertEqual((await self.call())['reason'],'not_ready')
        self.assertFalse((await self.call('check_ready'))['ready'])

    async def test_first_read_pending_keeps_action(self):
        entered=asyncio.Event();release=asyncio.Event()
        async def opened():entered.set();await release.wait();return self.position
        self.reader.async_open.side_effect=opened
        task=asyncio.create_task(self.integration.async_setup_entry(self.hass,self.entry))
        await entered.wait()
        self.assertEqual((await self.call())['reason'],'not_ready')
        release.set();await task

    async def test_setup_failure_retry_keeps_action(self):
        from homeassistant.exceptions import ConfigEntryNotReady
        self.reader.async_open.side_effect=ConnectionError('offline')
        with self.assertRaises(ConfigEntryNotReady):await self.integration.async_setup_entry(self.hass,self.entry)
        self.assertEqual((await self.call())['reason'],'not_ready')
        self.reader.async_open.side_effect=None
        await self.loaded()
        self.assertTrue((await self.call())['confirmed'])

    async def test_unload_keeps_action_and_unconfirmed_response(self):
        runtime=await self.loaded()
        await self.integration.async_unload_entry(self.hass,self.entry)
        self.assertTrue(runtime.closed)
        self.assertEqual((await self.call())['reason'],'not_ready')

    async def test_invalid_entity_is_configuration_error(self):
        from homeassistant.exceptions import ServiceValidationError
        with self.assertRaises(ServiceValidationError):await self.call(entity_id='sensor.wrong')

    async def test_loaded_offline_and_fresh_recovery(self):
        runtime=await self.loaded()
        self.reader.async_read.side_effect=ConnectionError('reboot')
        self.assertFalse((await self.call())['confirmed'])
        self.assertFalse(runtime.connected)
        self.assertFalse((await self.call('check_ready'))['ready'])
        from ptz_telemetry.monitor import Position
        self.reader.async_read.side_effect=lambda:Position(100,200,datetime.now(timezone.utc))
        self.assertTrue((await self.call('check_ready'))['ready'])
        self.assertTrue(runtime.connected)
        self.assertTrue((await self.call())['confirmed'])

    async def test_probe_is_single_read_and_never_confirms_arrival(self):
        runtime=await self.loaded()
        result=await self.call('check_ready')
        self.assertTrue(result['ready'])
        self.assertNotIn('confirmed',result)
        self.reader.async_read.assert_awaited_once()
        self.assertFalse(runtime.stable_intervals)
        self.assertEqual(runtime.requested_destination,'')

    async def test_stale_probe_is_rejected(self):
        from ptz_telemetry.monitor import Position
        await self.loaded()
        self.reader.async_read.side_effect=None
        self.reader.async_read.return_value=Position(100,200,datetime.now(timezone.utc)-timedelta(seconds=2))
        self.assertEqual((await self.call('check_ready'))['reason'],'stale')

    async def test_unload_cancels_confirmation_before_logout(self):
        runtime=await self.loaded();entered=asyncio.Event()
        async def blocked():entered.set();await asyncio.Event().wait()
        self.reader.async_read.side_effect=blocked
        task=asyncio.create_task(self.call())
        await entered.wait()
        await self.integration.async_unload_entry(self.hass,self.entry)
        with self.assertRaises(asyncio.CancelledError):await task
        self.assertFalse(runtime.stable_intervals)
        self.reader.async_close.assert_awaited_once()

    async def test_platform_failure_does_not_remove_actions(self):
        self.hass.config_entries.async_forward_entry_setups.side_effect=RuntimeError('platform failed')
        with self.assertRaises(RuntimeError):await self.integration.async_setup_entry(self.hass,self.entry)
        self.assertEqual((await self.call())['reason'],'not_ready')

    async def test_probe_does_not_overwrite_confirmed_status(self):
        runtime=await self.loaded()
        await self.call();self.assertEqual(runtime.status,'confirmed')
        await self.call('check_ready');self.assertEqual(runtime.status,'confirmed')

    async def test_sensor_availability_tracks_runtime(self):
        from ptz_telemetry.sensor import PTZPositionSensor
        runtime=await self.loaded()
        entry=SimpleNamespace(unique_id='fake',title='Fake')
        sensor=PTZPositionSensor(runtime,entry)
        self.assertTrue(sensor.available)
        runtime.connected=False;self.assertFalse(sensor.available)
        runtime.connected=True;runtime.closed=True;self.assertFalse(sensor.available)
