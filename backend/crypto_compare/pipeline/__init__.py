"""The four-step pipeline: study -> patterns -> strategies -> live signals.

Each step reads what the step before it saved, so a live signal can be traced back to the
strategy that produced it, the patterns that strategy trades, and the study those patterns
were found in.

``bars``      one-minute bars from the research store and the 5m / 15m / 30m / 1h bars built from them
``events``    Bitcoin impacts, what every coin was doing when one happened, and what followed
``analysis``  step 1: how the selected coins respond to a Bitcoin impact (a saved study)
``training``  step 2: named patterns ranked by a walk-forward test, and the model behind the percentages
``builder``   step 3: stop-loss and three take-profit levels searched for the chosen patterns
``live``      step 4: the chosen strategy read on the bars that have just closed
``store``     the saved studies, trainings and strategies

Nothing here places orders.
"""
