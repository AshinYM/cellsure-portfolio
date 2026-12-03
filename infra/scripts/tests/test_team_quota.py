"""팀 쿼터 계산 도우미: 단위 해석과 초과 판정."""
import unittest

from team_quota import FE_BE_ROLLING, HARD, amount, headroom


def container(cpu_request, memory_request, cpu_limit, memory_limit):
    return {'resources': {'requests': {'cpu': cpu_request, 'memory': memory_request},
                          'limits': {'cpu': cpu_limit, 'memory': memory_limit}}}


class TeamQuotaTests(unittest.TestCase):
    def test_millicores_and_mebibytes_are_read_as_integers(self):
        self.assertEqual((250, 384), (amount('250m'), amount('384Mi')))

    def test_headroom_subtracts_fe_be_rollout_and_given_containers(self):
        left = headroom([container('100m', '128Mi', '200m', '256Mi')])
        self.assertEqual(HARD[('limits', 'cpu')] - FE_BE_ROLLING[('limits', 'cpu')] - 200, left[('limits', 'cpu')])

    def test_going_over_the_limit_gives_negative_headroom(self):
        over = HARD[('limits', 'cpu')] - FE_BE_ROLLING[('limits', 'cpu')] + 1
        self.assertEqual(-1, headroom([container('0m', '0Mi', f'{over}m', '0Mi')])[('limits', 'cpu')])


if __name__ == '__main__':
    unittest.main()
