"""Response delivery failures must never replay a business operation."""
from unittest import TestCase, main
from unittest.mock import Mock, patch, call
from urllib.error import URLError, HTTPError
from sample_relay import Pull

class DeliveryTests(TestCase):
    def exercise(self, events, count):
        relay=object.__new__(Pull)
        relay.gateway=Mock(count=1)
        relay.gateway.exchange.return_value=b'reply'
        relay.post=Mock(side_effect=events)
        with patch('sample_relay.time.sleep'), patch('builtins.print'):
            relay.answer('one',b'request')
        relay.gateway.exchange.assert_called_once_with(b'request')
        self.assertEqual(relay.post.call_args_list,[call('respond',b'reply','one')]*count)
    def test_connection(self):
        self.exercise([URLError('connection'),TimeoutError(),(200,'',b'')],3)
    def test_gateway(self):
        self.exercise([HTTPError('',503,'',{},None),(200,'',b'')],2)
    def test_auth_failure(self):
        self.exercise([HTTPError('',403,'',{},None)],1)
    def test_bounded(self):
        self.exercise([TimeoutError()]*4,3)
if __name__=='__main__':main()