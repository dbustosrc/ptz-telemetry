# Changelog

## 0.1.3

- Keep actions registered while a device is starting, offline, retrying setup, or reloading.
- Return an explicit unconfirmed response while a configured sensor is not ready.
- Add a bounded read-only readiness check so consumers can qualify connectivity before issuing movement commands.
- Expose connection availability and cancel active observations before closing a device session.
- Cover delayed startup, reloads, outages, cancellation, and action compatibility with native Home Assistant tests.

## 0.1.2

- Use the Reolink library version managed by Home Assistant to preserve compatibility with its native integration.

## 0.1.1

- Publish bounded measured destination intervals with optional opaque destination labels for temporal geometry consumers.
- Expose the beginning of the confirmed pair of fresh readings without extrapolating arrival outside that interval.
- Clear observation state when a request is cancelled and retain the last requested destination for bounded recovery consumers.

## 0.1.0

- Adds read-only PTZ position telemetry for compatible Reolink cameras.
- Adds a bounded destination-confirmation action based on consecutive physical
  position readings, with explicit timeout and unavailable results.
