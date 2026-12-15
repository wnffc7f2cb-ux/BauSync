import re
from knowledge_base import FAQ
from requests import create_request
from logger import write_log

class BauSync:
    def __init__(self):
        self.name = "BauSync"
        self.status = "Готов к работе"

    def start(self):
        print("\nЗдравствуйте! Я BauSync.")
        print("Я помогу организовать групповую консультацию.")
        print(self.status)

        while True:
            print("\nВыберите действие:")
            print("1. Задать вопрос")
            print("2. Создать заявку на консультацию")
            print("3. Жалоба или проблема")
            print("4. Выход")

            choice = input("\nВаш выбор: ").strip()

            if choice == "1":
                message = input("\nВведите ваш вопрос: ")

                category = self.classify_message(message)
                answer = self.find_answer(message)

                print("\nКатегория:", category)
                print("Ответ BauSync:", answer)

                write_log(
                    "Вопрос",
                    f"Сообщение: {message}. Ответ: {answer}"
                )

            elif choice == "2":
                request = create_request()

                if request:
                    write_log(
                        "Заявка",
                        f"Создана заявка {request.request_id}. "
                        f"Статус: {request.status}"
                    )

            elif choice == "3":
                message = input("\nОпишите вашу проблему: ")

                print("\nКатегория:", self.classify_message(message))
                print("Обращение принято.")
                print(
                    "Оно будет передано ответственному сотруднику."
                )

                write_log(
                    "Жалоба",
                    f"Обращение: {message}"
                )

            elif choice == "4":
                print("\nСпасибо за обращение! До свидания.")
                break

            else:
                print("\nНеверный выбор. Введите число от 1 до 4.")

    def classify_message(self, message):
        message = message.lower()

        if any(word in message for word in [
            "жалоба", "недоволен", "недовольна",
            "проблема", "не работает"
        ]):
            return "Жалоба"

        elif any(word in message for word in [
            "заявка", "записаться", "консультация",
            "запись", "подать", "оставить"
        ]):
            return "Заявка на консультацию"

        elif any(word in message for word in [
            "как", "когда", "где", "можно ли", "кто"
        ]):
            return "Вопрос"

        else:
            return "Другое обращение"

    def find_answer(self, message):
        message = message.lower()
        message = re.sub(r"[^\w\s]", "", message)

        synonyms = {
            "оставить": "подать",
            "записаться": "подать",
            "запись": "заявка",
            "разрешено": "можно",
            "разрешается": "можно",
            "встреча": "консультация",
            "встречу": "консультация",
            "решает": "решение"
        }

        words = message.split()
        words = [synonyms.get(word, word) for word in words]

        stop_words = {
            "кто", "что", "как", "можно", "ли", "мне",
            "пожалуйста", "а", "и", "в", "на", "для",
            "это", "есть", "будет"
        }

        message_words = set(words) - stop_words

        best_answer = None
        best_score = 0

        for question, answer in FAQ.items():
            question = re.sub(
                r"[^\w\s]", "", question.lower()
            )

            question_words = set(question.split()) - stop_words

            common_words = message_words & question_words
            score = len(common_words)

            if score > best_score:
                best_score = score
                best_answer = answer

        if best_score >= 1:
            return best_answer

        return (
            "Не удалось найти ответ. "
            "Передаю обращение ответственному сотруднику."
        )

if __name__ == "__main__":1
    bot = BauSync()
    bot.start()