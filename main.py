"""Практическая работа 12.1. Кредитный калькулятор с конвертацией платежа."""

import math
import queue
import sqlite3
import threading
import tkinter
from datetime import datetime
from tkinter import ttk

from api import fetch_rates
from db import get_saved_currencies, get_saved_rate, init_db, save_rate


def loan_payment(amount: float, months: int, annual_interest: float) -> float:
    """Аннуитетный платёж. Ставка задаётся в процентах за год."""
    if (
        not all(math.isfinite(x) and x > 0 for x in (amount, months, annual_interest))
        or int(months) != months
    ):
        raise ValueError(
            "Сумма и ставка должны быть больше 0, срок — целым числом больше 0"
        )
    monthly_rate = annual_interest / 1200
    if monthly_rate == 0:
        raise ValueError("Слишком маленькая ставка")
    # expm1/log1p сохраняют точность при маленькой процентной ставке.
    denominator = -math.expm1(-months * math.log1p(monthly_rate))
    payment = amount * (monthly_rate / denominator)
    if not math.isfinite(payment) or not math.isfinite(payment * months):
        raise ValueError("Слишком большие значения для расчёта")
    return payment


class CurrencyConverterApp(tkinter.Tk):
    def __init__(self):
        super().__init__()
        self.title("Кредитный калькулятор и конвертер валют")
        self.geometry("650x740")
        self.minsize(600, 700)
        self.monthly_payment = None
        self.updating = False
        self.results = queue.Queue()
        self.create_widgets()
        try:
            init_db()
            self.load_currencies()
            self.log(
                "База данных готова. Для получения актуальных данных обновите курсы."
            )
        except sqlite3.Error as error:
            self.log(f"Ошибка базы данных: {error}")
        for variable in (self.loan_var, self.loan_time_var, self.annual_interest_var):
            variable.trace_add("write", self.clear_calculation)
        self.target_var.trace_add("write", lambda *_: self.result_label.config(text=""))

    def create_widgets(self):
        body = ttk.Frame(self, padding=18)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(14, weight=1)
        self.loan_var = tkinter.StringVar(value="100000")
        self.loan_time_var = tkinter.StringVar(value="12")
        self.annual_interest_var = tkinter.StringVar(value="17")
        fields = (
            ("Сумма кредита, RUB", self.loan_var),
            ("Срок кредита, месяцев", self.loan_time_var),
            ("Годовая ставка, %", self.annual_interest_var),
        )
        for row, (label, variable) in enumerate(fields):
            ttk.Label(body, text=label).grid(row=row, column=0, sticky="w", pady=6)
            ttk.Entry(body, textvariable=variable).grid(
                row=row, column=1, sticky="ew", pady=6
            )
        ttk.Button(body, text="Рассчитать", command=self.calculate_loan).grid(
            row=3, column=0, columnspan=2, pady=10
        )
        self.monthly_label = ttk.Label(
            body, text="Ежемесячный платёж: —", font=("Arial", 11, "bold")
        )
        self.loan_sum_label = ttk.Label(body, text="Сумма всех платежей: —")
        self.interest_label = ttk.Label(body, text="Начисленные проценты: —")
        for row, label in enumerate(
            (self.monthly_label, self.loan_sum_label, self.interest_label), 4
        ):
            label.grid(row=row, column=0, columnspan=2, sticky="w", pady=7)
        self.base_var = tkinter.StringVar(value="RUB")
        ttk.Label(body, text="Базовая валюта").grid(row=7, column=0, sticky="w", pady=6)
        ttk.Label(body, textvariable=self.base_var).grid(row=7, column=1, sticky="w")
        self.target_var = tkinter.StringVar()
        ttk.Label(body, text="Целевая валюта").grid(row=8, column=0, sticky="w", pady=6)
        self.target_entry = ttk.Combobox(
            body, textvariable=self.target_var, state="readonly"
        )
        self.target_entry.grid(row=8, column=1, sticky="ew")
        ttk.Button(body, text="Конвертировать платёж", command=self.convert).grid(
            row=9, column=0, columnspan=2, pady=8
        )
        self.result_label = ttk.Label(body, text="", wraplength=570)
        self.result_label.grid(row=10, column=0, columnspan=2, sticky="w", pady=8)
        self.update_button = ttk.Button(
            body, text="Обновить курсы", command=self.update_db
        )
        self.update_button.grid(row=11, column=0, columnspan=2, pady=8)
        ttk.Label(
            body,
            text="Источник: https://www.cbr-xml-daily.ru/\n"
            "Конвертация использует сохранённый курс, без комиссий.",
        ).grid(row=12, column=0, columnspan=2, sticky="w")
        ttk.Label(body, text="Журнал действий").grid(
            row=13, column=0, sticky="w", pady=(12, 4)
        )
        self.log_text = tkinter.Text(
            body, height=8, width=60, state="disabled", wrap="word"
        )
        self.log_text.grid(row=14, column=0, columnspan=2, sticky="nsew")

    def log(self, message: str):
        self.log_text.config(state="normal")
        self.log_text.insert("end", f"[{datetime.now():%H:%M:%S}] {message}\n")
        self.log_text.see("end")
        self.log_text.config(state="disabled")

    def is_loan_invalid(self, value: float, message: str) -> bool:
        if not math.isfinite(value) or value <= 0:
            self.log(message)
            return True
        return False

    def clear_calculation(self, *_):
        self.monthly_payment = None
        self.monthly_label.config(text="Ежемесячный платёж: —")
        self.loan_sum_label.config(text="Сумма всех платежей: —")
        self.interest_label.config(text="Начисленные проценты: —")
        self.result_label.config(text="")

    def calculate_loan(self):
        self.clear_calculation()
        try:
            amount, months, interest = [
                float(var.get().strip().replace(",", "."))
                for var in (self.loan_var, self.loan_time_var, self.annual_interest_var)
            ]
            for value, name in (
                (amount, "Сумма"),
                (months, "Срок"),
                (interest, "Ставка"),
            ):
                if self.is_loan_invalid(
                    value, f"{name} должен быть конечным числом больше 0."
                ):
                    return
            if not months.is_integer():
                raise ValueError("Количество месяцев должно быть целым")
            payment = loan_payment(amount, int(months), interest)
        except (ValueError, OverflowError) as error:
            self.log(f"Проверьте введённые числа: {error}")
            return
        self.monthly_payment = payment
        total = payment * months
        self.monthly_label.config(text=f"Ежемесячный платёж: {payment:,.2f} RUB")
        self.loan_sum_label.config(text=f"Сумма всех платежей: {total:,.2f} RUB")
        self.interest_label.config(
            text=f"Начисленные проценты: {total - amount:,.2f} RUB"
        )
        self.log(
            f"Кредит рассчитан: {amount:.2f} RUB, {int(months)} мес., {interest:g}% годовых."
        )

    def convert(self):
        self.result_label.config(text="")
        if self.monthly_payment is None:
            self.log("Сначала рассчитайте кредит.")
            return
        currency = self.target_var.get()
        if not currency:
            self.log("Сначала обновите курсы и выберите валюту.")
            return
        try:
            rate = get_saved_rate(currency)
            if rate is None or not math.isfinite(rate) or rate <= 0:
                raise ValueError("Некорректный сохранённый курс")
            converted = self.monthly_payment / rate
            if not math.isfinite(converted):
                raise ValueError("Слишком большое значение для конвертации")
        except (sqlite3.Error, ValueError) as error:
            self.log(f"Ошибка конвертации: {error}")
            return
        self.result_label.config(
            text=f"Ежемесячный платёж: {converted:,.2f} {currency}"
        )
        self.log(f"Конвертация по сохранённому курсу: 1 {currency} = {rate:g} RUB.")

    def load_currencies(self):
        currencies = get_saved_currencies()
        self.target_entry.config(values=currencies)
        if self.target_var.get() not in currencies:
            self.target_var.set(
                "USD" if "USD" in currencies else (currencies[0] if currencies else "")
            )

    def update_db(self):
        if self.updating:
            return
        self.updating = True
        self.update_button.config(state="disabled")
        self.log("Запрашиваю курсы валют…")

        # Поток только получает данные. Все обращения к tkinter идут из главного потока.
        def fetch():
            try:
                self.results.put((fetch_rates(), None))
            except Exception as error:
                self.results.put((None, str(error)))

        threading.Thread(target=fetch, daemon=True).start()
        self.after(100, self.finish_update)

    def finish_update(self):
        try:
            data, error = self.results.get_nowait()
        except queue.Empty:
            self.after(100, self.finish_update)
            return
        try:
            if error:
                raise RuntimeError(error)
            if not data or not data.get("Valute"):
                raise ValueError("Нет курсов для обновления")
            for code, item in data["Valute"].items():
                save_rate(
                    int(item["NumCode"]),
                    code,
                    float(item["Value"]) / float(item["Nominal"]),
                )
            self.load_currencies()
            self.result_label.config(text="")
            self.log(
                f"Курсы обновлены: {len(data['Valute'])} валют. Дата API: {data.get('Date', 'не указана')}."
            )
        except (sqlite3.Error, RuntimeError, ValueError) as error:
            self.log(
                f"Ошибка обновления: {error}. Ранее сохранённые курсы остаются доступны."
            )
        finally:
            self.updating = False
            self.update_button.config(state="normal")


if __name__ == "__main__":
    CurrencyConverterApp().mainloop()
