class ConsultBot:
    def __init__(self):
        self.name = "ConsultBot"
        self.status = "Готов к работе"

    def start(self):
        print("Здравствуйте! Я ConsultBot.")
        print("Я помогу организовать групповую консультацию.")
        print(self.status)

if __name__ == "__main__":
    bot = ConsultBot()
    bot.start()