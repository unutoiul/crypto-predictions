"""The trade desk: what a trader checks before entering a position.

Three read-outs, each built to say how far it can be trusted:

backdrop  market and macro conditions that help or hurt alt-coins right now, with what
          followed the same conditions in the past
events    scheduled releases and expiries ahead, with how far prices moved around the same
          kind of event before
forecast  for every coin, the probability that it is higher in 1, 4 and 24 hours, the size of
          the move to expect, and whether forecasts this confident paid after costs when
          they were tested on data the model had not seen

``feeds`` is the only module here that touches the network.

Nothing in this package is trading advice. All results are hypothetical.
"""
