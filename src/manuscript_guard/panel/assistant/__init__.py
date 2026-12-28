"""The desktop app's assistant, as far as it talks to a model provider.

A person talks with a model of their choice about their paper, and the model reads the paper
through tools. What goes to the provider is the person's decision, made once for each
conversation: `agreement` says what they are asked, as data with a fingerprint, and refuses
what they did not agree to; `custodian` holds it to a data custodian who restricts sending. `turn`
is one turn of the conversation: the request, the tools the model asks for, and its answer.

It is part of `panel/`, the one package that calls a model, so no gate imports it and a test
holds that. Nothing is wired into `serve` yet, and nothing here is offered to a user.
"""
