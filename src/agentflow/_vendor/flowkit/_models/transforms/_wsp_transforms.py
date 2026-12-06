"""
Transform classes compatible with FlowJo 10 workspace imports.

Biexponential lookup tables are generated via BSD-3-Clause
``flowutils.transforms.logicle_inverse`` (Parks, Roederer & Moore, 2006,
Cytometry Part A 69A:541-551).
"""
import flowutils
import numpy as np
from scipy import interpolate
from ._base_transform import Transform


def _biex_to_logicle_params(pos=4.418540, neg=0.0, width_basis=-10, max_value=262144.000029):
    """Map FlowJo biexponential parameters to Parks-Roederer-Moore (2006) Logicle parameters."""
    t_val = float(max_value)
    if t_val <= 0:
        raise ValueError("max_value must be positive")
    m_val = float(pos)
    if m_val <= 0:
        raise ValueError("pos decades must be positive")
    wb = float(width_basis)
    w_val = 0.5 * float(np.log10(-wb)) if wb < 0 else 0.0
    w_val = float(np.clip(w_val, 0.0, max(0.0, 0.5 * m_val - 1e-6)))
    a_val = max(float(neg), 0.0)
    a_val = float(np.clip(a_val, -w_val, max(-w_val, m_val - 2.0 * w_val)))
    return t_val, m_val, w_val, a_val


def generate_biex_lut(channel_range=4096, pos=4.418540, neg=0.0, width_basis=-10, max_value=262144.000029):
    """
    Generate a monotonic biexponential lookup table using BSD-3-Clause FlowUtils Logicle.

    :param channel_range: Maximum positive value of the output range
    :param pos: Number of decades
    :param neg: Number of extra negative decades
    :param width_basis: Controls the linear region around zero (negative value, e.g. -10)
    :param max_value: Maximum input value to scale
    :return: Tuple ``(input_values, output_values)`` of 1D NumPy arrays
    """
    n_points = int(channel_range) + 1
    if n_points < 2:
        raise ValueError("channel_range must be at least 1")
    t_val, m_val, w_val, a_val = _biex_to_logicle_params(
        pos=pos, neg=neg, width_basis=width_basis, max_value=max_value
    )
    y_norm = np.linspace(0.0, 1.0, n_points, dtype=float)
    x_values = flowutils.transforms.logicle_inverse(
        y_norm.reshape(-1, 1),
        [0],
        t=t_val,
        m=m_val,
        w=w_val,
        a=a_val,
    )[:, 0]
    y_values = np.arange(n_points, dtype=float)
    return x_values, y_values


class WSPLogTransform(Transform):
    """
    Logarithmic transform for FlowJo 10 workspace compatibility.

    :param offset: A positive number used to offset event data
    :param decades: A positive number for the desired number of decades
    """
    def __init__(self, offset, decades):
        Transform.__init__(self)

        self.offset = offset
        self.decades = decades

    def __repr__(self):
        return (
            f'{self.__class__.__name__}('
            f'offset: {self.offset}, decades: {self.decades})'
        )

    def apply(self, events):
        """
        Apply transform to given events.

        :param events: NumPy array of FCS event data
        :return: NumPy array of transformed events
        """
        new_events = np.copy(events)
        new_events[new_events < self.offset] = self.offset
        new_events = 1. / self.decades * (np.log10(new_events) - np.log10(self.offset))

        return new_events


class WSPBiexTransform(Transform):
    """
    Biexponential lookup-table transform for FlowJo 10 workspace compatibility,
    implemented cleanly via BSD-3-Clause FlowUtils Logicle (Parks et al., 2006).

    :param negative: Extra negative decades (float)
    :param width: Width basis controlling linear compression around zero (float, e.g. -10)
    :param positive: Number of positive decades (float)
    :param max_value: Top of scale (default=262144.000029)
    """
    def __init__(
        self,
        negative=0,
        width=-10,
        positive=4.418540,
        max_value=262144.000029
    ):
        Transform.__init__(self)

        self.negative = negative
        self.width = width
        self.positive = positive
        self.max_value = max_value

        x, y = generate_biex_lut(neg=self.negative, width_basis=self.width, pos=positive, max_value=max_value)

        self._lut_func = interpolate.interp1d(
            x, y, kind='linear', bounds_error=False, fill_value=(np.min(y), np.max(y))
        )
        self._inverse_lut_func = interpolate.interp1d(
            y, x, kind='linear', bounds_error=False, fill_value=(np.min(x), np.max(x))
        )

    def __repr__(self):
        return (
            f'{self.__class__.__name__}('
            f'width: {self.width}, neg: {self.negative}, pos: {self.positive}, top: {self.max_value})'
        )

    def apply(self, events):
        """
        Apply transform to given events.

        :param events: NumPy array of FCS event data
        :return: NumPy array of transformed events
        """
        return self._lut_func(events)

    def inverse(self, events):
        """
        Apply the inverse transform to given events.

        :param events: NumPy array of FCS event data
        :return: NumPy array of inversely transformed events
        """
        return self._inverse_lut_func(events)
