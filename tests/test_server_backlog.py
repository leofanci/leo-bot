"""A page load opens many connections at once: none may be dropped before a thread accepts it."""
import inspect
import unittest

from dashboard import server


class ServerBacklog(unittest.TestCase):
    def test_a_burst_of_connections_fits_in_the_queue(self):
        self.assertGreaterEqual(server.DashboardServer.request_queue_size, 128)

    def test_the_app_runs_on_it(self):
        self.assertIn('DashboardServer(("127.0.0.1", args.port), Handler)', inspect.getsource(server.main))
