from chatterbot import ChatBot
from chatterbot.trainers import ListTrainer

"""
This example shows how to create a chat bot that
will learn responses based on an additional feedback
element from the user.
"""

# Uncomment the following line to enable verbose logging
# import logging
# logging.basicConfig(level=logging.INFO)

# Train only on explicit corrections, not on the bot's own replies.
bot = ChatBot(
    'Feedback Learning Bot',
    storage_adapter='chatterbot.storage.SQLStorageAdapter',
    read_only=True
)
trainer = ListTrainer(bot, show_training_progress=False)


def get_feedback():

    text = input()

    if 'yes' in text.lower():
        return True
    elif 'no' in text.lower():
        return False
    else:
        print('Please type either "Yes" or "No"')
        return get_feedback()


print('Type something to begin...')

# The following loop will execute each time the user enters input
while True:
    try:
        question = input()
        response = bot.get_response(question)

        print('\n Is "{}" a coherent response to "{}"? \n'.format(
            response.text,
            question
        ))
        if get_feedback() is False:
            print('please input the correct one')
            correct_response = input()
            # BestMatch scores the question. Training adds a possible answer
            # without overriding other answers or setting their confidence.
            trainer.train([question, correct_response])
            print('Responses added to bot!')

    # Press ctrl-c or ctrl-d on the keyboard to exit
    except (KeyboardInterrupt, EOFError, SystemExit):
        break
