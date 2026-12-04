"""Comprehensive tests for Module 8: protocol, serial client, simulator, alert bridge, & M6/M7 links."""

import time
import unittest

import numpy as np

from src.decision import DecisionState, FatigueDecisionEngine, HardwareAlertCue, load_decision_config
from src.embedded import (
    AckPacket,
    AlertBridge,
    AlertCommandPacket,
    ConnectionState,
    DeviceConnectionError,
    ECGSamplePacket,
    EmbeddedDeviceClient,
    EmbeddedDeviceManager,
    HealthTelemetryPacket,
    InMemorySerialTransport,
    PacketValidationError,
    RealPySerialTransport,
    SimulatedEmbeddedDevice,
    decode_packet,
    encode_alert_command,
    encode_ecg_packet,
    encode_health_packet,
    load_embedded_config,
)
from src.realtime.buffers import ECGRollingBuffer, VisionRollingBuffer
from src.realtime.config import SerialECGAdapterConfig, load_realtime_config
from src.realtime.ecg_worker import ECGWorker, SerialECGAdapter
from src.realtime.types import PipelineStatus, RealtimePredictionOutput
from src.realtime.window_builder import WindowBuilder


class TestModule8ProtocolAndValidation(unittest.TestCase):
    """Tests packet encoding/decoding, ADC scaling, invalid fields, and M6 compatibility."""

    def test_encode_decode_ecg_health_alert_and_adc_scaling(self) -> None:
        raw_line = encode_ecg_packet(
            device_id="node-a", seq=5, timestamp_ms=1250.5, raw_adc=2548, lead_off=False, is_simulated=True
        )
        pkt_counts = decode_packet(raw_line, adc_zero_offset=2048.0, adc_scale_to_mv=None)
        self.assertIsInstance(pkt_counts, ECGSamplePacket)
        self.assertEqual(pkt_counts.units, "adc_counts")
        self.assertEqual(pkt_counts.scaled_value, 500.0)
        self.assertTrue(pkt_counts.is_simulated)

        pkt_mv = decode_packet(raw_line, adc_zero_offset=2048.0, adc_scale_to_mv=0.5)
        self.assertEqual(pkt_mv.units, "mV")
        self.assertEqual(pkt_mv.scaled_value, 250.0)

        # Verify Module 6 SerialECGAdapter parses Module 8 ECG lines directly
        m6_adp = SerialECGAdapter(
            SerialECGAdapterConfig(packet_format="json_line", channel="ecg", timestamp_unit="ms")
        )
        parsed = m6_adp._parse_line(raw_line, host_now=500.0)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed[0], 500.0)
        self.assertEqual(parsed[1], 2548.0)

        # Health packet & alert packet roundtrip
        h_line = encode_health_packet(
            device_id="node-a",
            seq=1,
            timestamp_ms=2000.0,
            uptime_ms=2000,
            battery_supported=True,
            battery_v=3.92,
            battery_pct=84.5,
            charging=True,
        )
        hpkt = decode_packet(h_line)
        self.assertIsInstance(hpkt, HealthTelemetryPacket)
        self.assertTrue(hpkt.battery_supported)
        self.assertEqual(hpkt.battery_pct, 84.5)
        self.assertTrue(hpkt.charging)

        bridge = AlertBridge()
        cmd = bridge.from_hardware_cue(
            HardwareAlertCue(
                alert_id="a1",
                alert_level="WARNING",
                decision_state="FATIGUE_SUSPECTED",
                should_notify_driver=True,
                requires_acknowledgement=True,
                oled_headline="ATTENTION CHECK",
                oled_detail="Fatigue indicator elevated",
                audio_cue_code="SOFT_CHIME",
                haptic_cue_code="GENTLE_PULSE",
            )
        )
        apkt = decode_packet(encode_alert_command(cmd))
        self.assertIsInstance(apkt, AlertCommandPacket)
        self.assertEqual(apkt.level, "WARNING")
        self.assertLessEqual(apkt.max_vibration_ms, 800)

    def test_invalid_packets_missing_fields_and_out_of_range_rejected(self) -> None:
        bad_lines = [
            "",
            "not json",
            '{"v": 2, "type": "ecg", "device_id": "x", "seq": 1, "timestamp": 10, "ecg": 2000}',
            '{"v": 1, "type": "ecg", "device_id": "x", "seq": 1}',  # missing timestamp & ecg
            '{"v": 1, "type": "ecg", "device_id": "", "seq": 1, "timestamp": 10, "ecg": 2000}',
            '{"v": 1, "type": "ecg", "device_id": "x", "seq": 1, "timestamp": 10, "ecg": true}',
            '{"v": 1, "type": "ecg", "device_id": "x", "seq": 1, "timestamp": 10, "ecg": 9999}',  # out of bounds
            '{"v": 1, "type": "unknown", "seq": 1}',
        ]
        for line in bad_lines:
            with self.assertRaises(PacketValidationError, msg=line):
                decode_packet(line, adc_min_valid=0.0, adc_max_valid=4095.0)


class TestModule8ClientFaultsDisconnectAndAlertSafety(unittest.TestCase):
    """Tests sequence gaps, duplicates, disconnect/reconnect, and actuator safety bounds."""

    def test_sequence_gaps_duplicates_corrupt_and_disconnect_reconnect(self) -> None:
        cfg = load_embedded_config("configs/embedded.yaml")
        sim = SimulatedEmbeddedDevice(
            cfg.simulator,
            cfg.alerts,
            drop_seq_indices={3, 4},
            duplicate_seq_indices={2},
            corrupt_packet_indices={5},
            out_of_range_indices={6},
        )
        client = EmbeddedDeviceClient(cfg, sim.transport)
        client.open()
        self.assertEqual(client.get_status().connection_state, ConnectionState.CONNECTED)

        # Emit 8 simulated samples (1 ok, 2 ok+dup, 3-4 dropped, 5 corrupt, 6 out-of-range, 7 ok, 8 ok)
        for _ in range(8):
            sim.emit_next_sample()
        sim.emit_health_packet()

        valid_vals = []
        for _ in range(4):
            res = client.poll_next_ecg_sample(timeout_sec=0.05)
            if res is not None:
                valid_vals.append(res[1])
        # Drain health packet if remaining
        client.poll_next_ecg_sample(timeout_sec=0.02)

        st = client.get_status()
        self.assertEqual(len(valid_vals), 4)
        self.assertEqual(st.sequence_gaps, 4)     # dropped 3,4 AND rejected 5,6 before seq=7 arrived!
        self.assertEqual(st.duplicate_packets, 1) # duplicate seq=2 rejected
        self.assertEqual(st.invalid_packets, 2)   # corrupt seq=5 + out-of-range seq=6 rejected
        self.assertTrue(st.battery.supported)

        # Disconnect raises DeviceConnectionError clearly; reconnect restores link
        sim.simulate_disconnect()
        with self.assertRaises(DeviceConnectionError):
            client.poll_next_ecg_sample(timeout_sec=0.02)
        self.assertEqual(client.get_status().connection_state, ConnectionState.DISCONNECTED)

        sim.simulate_reconnect()
        client.open()
        sim.emit_next_sample()
        res_after = client.poll_next_ecg_sample(timeout_sec=0.05)
        self.assertIsNotNone(res_after)
        client.close()

        # Physical RealPySerialTransport fails cleanly when port unconfigured / unavailable
        real_t = RealPySerialTransport(port=None, baud_rate=115200, read_timeout_sec=0.1)
        with self.assertRaises(DeviceConnectionError):
            real_t.open()

    def test_alert_safe_startup_comms_timeout_cancel_and_shutdown_off(self) -> None:
        cfg = load_embedded_config("configs/embedded.yaml")
        cfg.alerts.comms_loss_safe_off_sec = 2.0
        cfg.alerts.max_vibration_ms = 500
        manager = EmbeddedDeviceManager(cfg, start_simulator_thread=False)
        manager.open()
        sim = manager.simulator
        assert sim is not None

        # 1. Startup forces ALL_OFF
        act0 = sim.get_actuator_state()
        self.assertFalse(act0.buzzer_active)
        self.assertFalse(act0.vibration_active)

        # 2. High-priority cue activates bounded OLED + buzzer + vibration
        dec_cfg = load_decision_config("configs/decision.yaml")
        dec_cfg.logging.enabled = False
        dec_cfg.temporal_filter.min_consecutive_suspect = 1
        dec_cfg.temporal_filter.min_consecutive_high = 1
        engine = FatigueDecisionEngine(dec_cfg, on_decision=manager.as_decision_callback())
        pred = RealtimePredictionOutput(
            timestamp="2026-12-04T11:00:00+00:00",
            monotonic_sec=10.0,
            window_id="w1",
            window_index=1,
            window_duration_sec=60.0,
            status=PipelineStatus.PREDICTION_READY,
            model_id="kss_multimodal_calibrated",
            model_version="1.0.0",
            prediction={"task": "kss_binary", "class": 1, "label": "Drowsy", "positive_probability": 0.90},
            modalities={"vision_available": True, "ecg_available": True, "model_modality": "multimodal", "is_late_fusion": False},
            quality={"camera_status": "GOOD", "ecg_status": "GOOD", "face_detection_pct": 95.0, "valid_rr_count": 50},
            features={"ear_mean": 0.21, "hr_mean_bpm": 70.0},
            processing={"window_ready": True, "inference_latency_ms": 1.0},
        )
        ev = engine.process_prediction(pred, now_monotonic_sec=10.0)
        self.assertEqual(ev.decision_state, DecisionState.HIGH_PRIORITY_REVIEW)
        act_on = sim.get_actuator_state()
        self.assertTrue(act_on.buzzer_active)
        self.assertTrue(act_on.vibration_active)

        # 3. Comms timeout forces actuators OFF automatically (no uncontrolled continuous vibration)
        sim.process_inbound_commands(now_monotonic_sec=time.monotonic() + 3.0)
        act_timeout = sim.get_actuator_state()
        self.assertFalse(act_timeout.buzzer_active)
        self.assertFalse(act_timeout.vibration_active)

        # 4. Re-trigger & explicit cancel clears actuators, and shutdown forces OFF
        pred2 = RealtimePredictionOutput(
            timestamp="2026-12-04T11:00:10+00:00",
            monotonic_sec=20.0,
            window_id="w2",
            window_index=2,
            window_duration_sec=60.0,
            status=PipelineStatus.PREDICTION_READY,
            model_id="kss_multimodal_calibrated",
            model_version="1.0.0",
            prediction={"task": "kss_binary", "class": 1, "label": "Drowsy", "positive_probability": 0.92},
            modalities={"vision_available": True, "ecg_available": True, "model_modality": "multimodal", "is_late_fusion": False},
            quality={"camera_status": "GOOD", "ecg_status": "GOOD", "face_detection_pct": 95.0, "valid_rr_count": 50},
            features={"ear_mean": 0.20, "hr_mean_bpm": 70.0},
            processing={"window_ready": True, "inference_latency_ms": 1.0},
        )
        engine.process_prediction(pred2, now_monotonic_sec=20.0)
        self.assertTrue(sim.get_actuator_state().buzzer_active)
        manager.cancel_alerts("TEST_CANCEL")
        self.assertFalse(sim.get_actuator_state().buzzer_active)
        self.assertFalse(sim.get_actuator_state().vibration_active)

        manager.close()
        self.assertFalse(sim.get_actuator_state().vibration_active)


class TestModule8CompatibilityWithModule6ECG(unittest.TestCase):
    """Tests streaming simulated ECG packets into Module 6 ECGWorker & WindowBuilder."""

    def test_simulated_ecg_feeds_module6_hrv_pipeline(self) -> None:
        cfg = load_embedded_config("configs/embedded.yaml")
        cfg.ecg_stream.sampling_rate_hz = 250.0
        cfg.ecg_stream.chunk_size_samples = 500
        cfg.simulator.sampling_rate_hz = 250.0
        cfg.simulator.heart_rate_bpm = 72.0

        rt_cfg = load_realtime_config("configs/realtime.yaml")
        rt_cfg.ecg.sampling_rate_hz = 250.0
        rt_cfg.ecg.chunk_size_samples = 500
        rt_cfg.camera.enabled = False

        manager = EmbeddedDeviceManager(cfg, start_simulator_thread=False)
        manager.open()
        sim = manager.simulator
        assert sim is not None

        # Stream 61s of simulated ECG in realistic 500-sample bursts through adapter -> buffer
        ecg_buf = ECGRollingBuffer(retention_sec=90.0)
        worker = ECGWorker(rt_cfg.ecg, buffer=ecg_buf, adapter=manager.as_ecg_adapter())
        for _ in range(31):
            for _ in range(500):
                sim.emit_next_sample()
            blk = manager.read_ecg_block()
            worker.push_block(blk)

        stats = ecg_buf.snapshot_stats()
        self.assertGreaterEqual(int(stats["count"]), 15000)

        wb = WindowBuilder(rt_cfg)
        win = wb.build_window(
            window_index=1,
            start_sec=float(stats["earliest_sec"]),
            end_sec=float(stats["earliest_sec"]) + 60.0,
            vision_buffer=VisionRollingBuffer(),
            ecg_buffer=ecg_buf,
            cam_status=worker.get_status(),  # disabled camera irrelevant here
            ecg_status=worker.get_status(),
        )
        self.assertTrue(win.ecg_available)
        self.assertTrue(win.ecg_quality_ok)
        self.assertIsNotNone(win.ecg_features)
        self.assertAlmostEqual(win.ecg_features["hr_mean_bpm"], 72.0, delta=2.0)
        self.assertGreaterEqual(win.valid_rr_count, 60)
        manager.close()
