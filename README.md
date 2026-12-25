# PTZ Telemetry

Read-only physical pan/tilt telemetry for Home Assistant. The first supported
provider is a Reolink camera exposing PTZ position through `reolink-aio`.
Other brands are not yet supported; ONVIF movement indicators are not used as
arrival evidence.

PTZ Telemetry uses the `reolink-aio` version selected by Home Assistant's
built-in Reolink integration. It does not need a configured Reolink entry and
keeps its own read-only connection.

Install this repository as a custom integration in HACS, restart Home Assistant,
then add **PTZ Telemetry** in Devices & Services. Supply a camera host, camera
credentials, telemetry port and channel. The default port is 9000; TCP is
selected by default. Credentials are stored in the Home Assistant config
entry, not in this repository. Each configured camera creates one diagnostic
sensor with the last measured pan, tilt and measurement time. Those attributes
are historical diagnostics, not proof of the camera's current position; use
the action response for arrival decisions.

Actions remain registered while a configured camera is offline or retrying setup.
A configured sensor without a loaded runtime returns an unconfirmed `not_ready`
response. Unknown entities remain validation errors.

`ptz_telemetry.check_ready` accepts the telemetry `entity_id` and returns `ready`,
`reason`, and `measured_at` after one fresh position query, bounded to three seconds.
It does not move the camera or establish arrival. Consumers can use it before a
movement and react to the sensor recovering from `unavailable`; they should keep
retries bounded and avoid triggering on every confirmation produced by their own
requests. Setup retries use Home Assistant's native lifecycle.

The `ptz_telemetry.confirm_destination` action is read-only. It returns
`confirmed: true` only after two consecutive fresh readings agree with the
requested coordinates within the selected tolerance. A timeout, lost connection
or superseded request returns `confirmed: false`; callers must not publish an
arrival state in those cases. The action does not command PTZ movement or infer
presence. It reads rapidly only while the action is running.

```yaml
- action: ptz_telemetry.confirm_destination
  data:
    entity_id: sensor.example_ptz_telemetry
    pan: 100
    tilt: 200
    tolerance: 25
    timeout: 12
  response_variable: ptz_confirmation
- condition: template
  value_template: "{{ ptz_confirmation.confirmed }}"
```

Use your camera's actual coordinates; these values are only an example.

An optional `destination` string labels a confirmation without introducing
room or camera-control logic. `settled_since` and `measured_at` bracket the two
compatible fresh readings. The sensor exposes up to 64 `stable_intervals` and
the `requested_destination`; consumers must not extrapolate those closed
intervals or treat the last position as a continuous motion monitor. Gaps
longer than three seconds do not publish a historical stability interval.

Run the deterministic check with `PYTHONPATH=custom_components python -m
unittest discover -s tests`.
