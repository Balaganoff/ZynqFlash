import unittest

from zynqflash.cli import parser
from zynqflash.sdr import assess, parse_probe


class Stage17Tests(unittest.TestCase):
    def test_probe_parser_preserves_values(self):
        self.assertEqual(parse_probe('fpga_state=operating\nsdr_irqs=53:0,54:3\n'),
                         {'fpga_state': 'operating', 'sdr_irqs': '53:0,54:3'})

    def test_hardware_readiness_requires_original_driver_and_iq_activity(self):
        result = assess({'websdr_binary': 'present', 'fpga_state': 'operating',
                         'platform_driver': 'bound', 'sdrdma_device': 'present',
                         'dt_node': 'present', 'test_source_active': '0', 'test_source_compiled': 'no',
                         'sdr_irqs': '53:1', 'sdrdma_sample_start': 'rx_irq=0',
                         'sdrdma_sample_end': 'rx_irq=1'})
        self.assertTrue(result['assessment']['fpga_driver_path_structurally_ready'])
        self.assertTrue(result['assessment']['irq_activity_observed'])
        self.assertFalse(result['assessment']['iq_transfer_confirmed'])
        self.assertFalse(result['assessment']['rf_reception_confirmed'])

    def test_iq_is_confirmed_only_by_driver_frame_counter(self):
        raw = {'websdr_binary': 'present', 'fpga_state': 'operating',
               'platform_driver': 'bound', 'sdrdma_device': 'present',
               'dt_node': 'present', 'test_source_active': '0',
               'sdr_irqs': '53:2', 'sdrdma_sample_start': 'rx_irq=1 rx_frames=1',
               'sdrdma_sample_end': 'rx_irq=2 rx_frames=2 rx_queued=2'}
        result = assess(raw)
        self.assertTrue(result['assessment']['iq_transfer_confirmed'])
        self.assertEqual(result['assessment']['iq_frames_captured'], 2)
        self.assertFalse(result['assessment']['rf_reception_confirmed'])

    def test_driver_can_bind_without_claiming_adc_or_iq(self):
        raw = {'websdr_binary': 'present', 'fpga_state': 'operating',
               'platform_driver': 'bound', 'sdrdma_device': 'present',
               'dt_node': 'present', 'test_source_active': '0',
               'sdr_irqs': '53:0', 'sdrdma_stats': 'rx_irq=0 rx_frames=0'}
        result = assess(raw)
        self.assertTrue(result['assessment']['fpga_driver_path_structurally_ready'])
        self.assertFalse(result['assessment']['iq_transfer_confirmed'])
        self.assertFalse(result['assessment']['external_sdr_adc_confirmed'])

    def test_live_capture_distinguishes_new_frames_from_history_and_reset(self):
        result = assess({
            'sdrdma_sample_start': 'rx_frames=10 wf0_frames=3 wf1_frames=9',
            'sdrdma_sample_end': 'rx_frames=14 wf0_frames=3 wf1_frames=1',
        })
        self.assertEqual(result['assessment']['iq_frames_captured'], 14)
        self.assertEqual(result['live_capture']['frame_deltas'],
                         {'rx_frames': 4, 'wf0_frames': 0, 'wf1_frames': None})
        missing = assess({'sdrdma_sample_end': 'rx_frames=1'})
        self.assertIsNone(missing['live_capture']['frame_deltas']['rx_frames'])

    def test_historic_rx_frames_with_fresh_waterfall_do_not_confirm_iq(self):
        result = assess({
            'platform_driver': 'bound', 'sdrdma_device': 'present',
            'sdrdma_sample_start': 'rx_irq=7 rx_frames=5 wf0_irq=1 wf0_frames=1',
            'sdrdma_sample_end': 'rx_irq=7 rx_frames=5 wf0_irq=2 wf0_frames=2',
        })
        self.assertFalse(result['assessment']['iq_transfer_confirmed'])
        self.assertEqual(result['live_capture']['irq_deltas']['rx_irq'], 0)
        self.assertEqual(result['live_capture']['frame_deltas']['wf0_frames'], 1)
        self.assertEqual(result['live_capture']['interval_seconds'], 2)

    def test_synthetic_or_missing_path_fails_closed(self):
        result = assess({'websdr_binary': 'present', 'fpga_state': 'operating',
                         'platform_driver': 'unbound', 'sdrdma_device': 'absent',
                         'dt_node': 'present', 'test_source_active': '1', 'test_source_compiled': 'yes',
                         'sdr_irqs': 'none'})
        self.assertFalse(result['assessment']['fpga_driver_path_structurally_ready'])
        self.assertFalse(result['assessment']['iq_transfer_confirmed'])
        self.assertTrue(any('synthetic test source' in x for x in result['assessment']['blockers']))

    def test_sdr_diagnose_help_is_exposed(self):
        args = parser().parse_args(['sdr', 'diagnose', '--target', '192.0.2.1'])
        self.assertEqual(args.command, 'sdr')
        self.assertEqual(args.sdr_command, 'diagnose')


if __name__ == '__main__':
    unittest.main()
