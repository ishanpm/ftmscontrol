import asyncio

from kivy.app import App, async_runTouchApp
from kivy.event import EventDispatcher
from kivy.uix.widget import Widget
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.uix.slider import Slider
from kivy.properties import NumericProperty, BooleanProperty, ListProperty, StringProperty

import pyvjoy as vj

from bleak import BleakScanner, BleakClient
from bleak.uuids import normalize_uuid_str
from pycycling.fitness_machine_service import FitnessMachineService


class FTMSAdapterClient(EventDispatcher):
    _client: BleakClient
    _ftms: FitnessMachineService
    client_ready = BooleanProperty(False)
    is_scanning = BooleanProperty(False)
    is_connecting = BooleanProperty(False)
    scan_results = ListProperty([])
    instant_speed = NumericProperty(0)
    instant_cadence = NumericProperty(0)
    instant_power = NumericProperty(0)

    def __init__(self):
        pass
    
    def scan(self):
        asyncio.create_task(self._do_scan())

    async def _do_scan(self):
        self.scan_results = []
        async with BleakScanner(
            service_uuids=[normalize_uuid_str("1826")],
        ) as scanner:
            print("Scanning")
            self.is_scanning = True
            try:
                async with asyncio.timeout(10):
                    async for dev, adv in scanner.advertisement_data():
                        print(dev, adv)
                        if dev.address not in self.scan_results:
                            self.scan_results.append(dev.address)
            except TimeoutError as e:
                print("Done scanning")
            finally:
                self.is_scanning = False

    def connect(self, address):
        asyncio.create_task(self._do_connect(address))
    
    def disconnect(self):
        if self._client is not None:
            print("Disconnecting")
            asyncio.create_task(self._client.disconnect())

    async def _do_connect(self, address):
        try:
            self.is_connecting = True
            self._client = BleakClient(address, timeout=10, disconnected_callback=self.on_disconnect)

            await self._client.connect()
            print("Connected")
            self.is_connecting = False

            self._ftms = FitnessMachineService(self._client)

            self._ftms.set_indoor_bike_data_handler(self.on_indoor_bike_data)
            await self._ftms.enable_indoor_bike_data_notify()

            self._ftms.set_control_point_response_handler(self.on_control_point_response)
            await self._ftms.enable_control_point_indicate()

            self.client_ready = True
        finally:
            self.is_connecting = False

    def on_indoor_bike_data(self, data):
        print("Received indoor bike data:")
        print(data)
        print()

        self.instant_speed = data.instant_speed
        self.instant_cadence = data.instant_cadence
        self.instant_power = data.instant_power

    def on_control_point_response(self, message):
        print("Received control point response:")
        print(message)
        print()
    
    def on_disconnect(self, client):
        print("Disconnected")
        self.client_ready = False

        self.instant_speed = 0
        self.instant_cadence = 0
        self.instant_power = 0


class FTMSAdapterRoot(GridLayout):
    controller: vj.VJoyDevice
    controller_ready: bool = False
    bike_value = NumericProperty(0)
    controller_value = NumericProperty(0)
    client = FTMSAdapterClient()
    controller_axis: StringProperty
    controller_axis_mode: StringProperty
    target_speed = NumericProperty(10)

    axis_choices = {"X":vj.HID_USAGE_X, "Y":vj.HID_USAGE_Y, "Z":vj.HID_USAGE_Z, "RX":vj.HID_USAGE_RX, "RY":vj.HID_USAGE_RY, "RZ":vj.HID_USAGE_RZ, "Slider 0":vj.HID_USAGE_SL0, "Slider 1":vj.HID_USAGE_SL1}
    axis_modes = ["Positive","Negative","Full", "Full Inverted"]

    def __init__(self, **kwargs):
        super(FTMSAdapterRoot, self).__init__(**kwargs)
        self.cols = 1

        # Init controller
        try:
            self.controller = vj.VJoyDevice(1)
            reset_controller(self.controller)
            self.controller_ready = True
        except Exception as e:
            print(e)

        self.client.scan()

    def scale_bike_value(self, value, mode):
        scaledValue = 0
        match mode:
            case "Positive":
                scaledValue = (value + 1) / 2
            case "Negative":
                scaledValue = (1 - value) / 2
            case "Full":
                scaledValue = value
            case "Full Inverted":
                scaledValue = 1 - value
        
        return int(max(0, min(32768, scaledValue*32768)))

    def on_controller_value(self, instance, value):
        print(value)
        if self.controller_ready:
            self.controller.set_axis(self.axis_choices[self.controller_axis], self.controller_value)

    def reset_controller(self):
        reset_controller(self.controller)

    def on_connect_press(self, device_select_text):
        if self.client.client_ready:
            self.client.disconnect()
        else:
            self.client.connect(device_select_text)
    
    def to_float(self, value, default):
        try:
            return float(value)
        except ValueError:
            return default



class FTMSAdapterApp(App):
    def build(self):
        return FTMSAdapterRoot()


def reset_controller(controller: vj.VJoyDevice):
    controller.reset()
    controller.set_axis(vj.HID_USAGE_X, 0x4000)
    controller.set_axis(vj.HID_USAGE_Y, 0x4000)
    controller.set_axis(vj.HID_USAGE_Z, 0x4000)
    controller.set_axis(vj.HID_USAGE_RX, 0)
    controller.set_axis(vj.HID_USAGE_RY, 0)
    controller.set_axis(vj.HID_USAGE_RZ, 0)

if __name__ == '__main__':
    app = FTMSAdapterApp()
    loop = asyncio.get_event_loop()
    loop.run_until_complete(app.async_run())
    loop.close()
