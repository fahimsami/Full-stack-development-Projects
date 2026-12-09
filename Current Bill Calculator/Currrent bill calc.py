print("Current Bill Calculator".center(50,"*"))
name = input("Enter your name: ")
print(f"Hello {name}, Welcome to the Current Bill Calculator!")

usage = float(input("Enter your total unit usage: "))
extra_charge = 50 
def calculate_bill(usage, vat):
    
    if usage < 0:
        print("Invalid input. Usage cannot be negative.")
    else:
        print(f"Your current usage is: {usage:.2f} units")    
        if usage <= 75:
            bill = usage * 5 
        
        elif 75<usage<=200:
            bill = 75*5 + (usage - 75)*7
       
        elif 200<usage<=300:
            bill = 75*5 + 125*7 + (usage -200)*8
        
        elif usage>300:
            bill = 75*5 + 125*7 + 100*8 + (usage - 300)*10

    return bill
        
if __name__ == "__main__":
    vat = 0.05
    bill = calculate_bill(usage, vat)
    total_bill = bill + extra_charge + ((bill+extra_charge) * vat)
    print(f"Your total bill is: ${total_bill:.2f}\n")
    print("Monthly Bill Summary".center(50,"*"))
    print(f"Usage: {usage} units")
    print(f"Base Bill: ${bill:.2f}")
    print(f"Extra Charge: ${extra_charge:.2f}")
    print(f"VAT: ${((bill+extra_charge) * vat):.2f}")
    print(f"Total Bill: ${total_bill:.2f}")
    print("\nThank you for using the Current Bill Calculator!".center(50,"*"))
    

